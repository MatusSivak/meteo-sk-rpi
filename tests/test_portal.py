import io
import json
from pathlib import Path
import tempfile
import time
from unittest.mock import patch

from aiohttp.test_utils import AioHTTPTestCase
from PIL import Image

from main import _populate_demo_state
from meteo_sk import admin, constants as c, portal
from meteo_sk.config import load_config
from meteo_sk.state import AppState, SpeedSample


class PortalTest(AioHTTPTestCase):
    async def get_application(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "config.json"
        with patch("getpass.getpass", return_value="example-test-password"), patch("builtins.print"):
            admin.setup(path)
        self.config_path=path
        self.s = AppState()
        _populate_demo_state(self.s)
        self.s.commute.tomtom_key = "private-api-key"
        self.s.camera.path = "private-camera-path"
        display = load_config(path).display
        if self._testMethodName == "test_custom_menu":
            display.views = [c.VIEW_INTERNET, c.VIEW_HOME]
        return admin.application(path, self.s, display)

    async def login(self):
        headers = {"X-Meteo": "1", "Origin": f"https://127.0.0.1:{self.server.port}"}
        r = await self.client.post("/api/login", headers=headers, json={"password": "example-test-password"})
        headers["Cookie"] = admin.COOKIE + "=" + r.cookies[admin.COOKIE].value
        return headers

    async def test_favorites_shared_with_portal(self):
        headers = await self.login()
        menu = await (await self.client.get("/api/portal", headers=headers)).json()
        self.assertEqual(menu["favorites"], list(c.DEFAULT_FAVORITES))
        settings = await (await self.client.get("/api/settings", headers=headers)).json()
        values = settings["values"]
        for invalid in ([True], [c.VIEW_HOME], [c.VIEW_AIR]*2, list(range(5))):
            r = await self.client.post("/api/settings", headers=headers,
                                       json={**values,"display.favorites":invalid})
            self.assertEqual(r.status, 400)
        values.update({"display.views":[c.VIEW_HOME,c.VIEW_AIR,c.VIEW_CAMERA],
                       "display.favorites":[c.VIEW_CAMERA,c.VIEW_TAPO,c.VIEW_AIR]})
        r = await self.client.post("/api/settings", headers=headers, json=values)
        self.assertEqual(r.status, 200)
        saved = await r.json()
        self.assertEqual(saved["values"]["display.favorites"], [c.VIEW_CAMERA,c.VIEW_AIR])
        # Running menu remains unchanged until the documented restart.
        menu = await (await self.client.get("/api/portal", headers=headers)).json()
        self.assertEqual(menu["favorites"], list(c.DEFAULT_FAVORITES))

    async def test_access_and_pages(self):
        s = self.s
        redirect = await self.client.get("/portal", allow_redirects=False)
        self.assertEqual(redirect.status, 302)
        self.assertEqual(redirect.headers["Location"], "/?portal=1")
        for path in ("/portal.js", "/api/portal", "/api/portal/19", "/api/portal/0/image"):
            self.assertEqual((await self.client.get(path)).status, 401)
        headers = await self.login()
        for path in ("/portal", "/portal.js"):
            response = await self.client.get(path, headers=headers)
            self.assertEqual(response.status, 200)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertIn("script-src 'self'", response.headers["Content-Security-Policy"])
            await response.read()
        for view in range(c.VIEW_COUNT):
            response = await self.client.get(f"/api/portal/{view}", headers=headers)
            self.assertEqual(response.status, 200, view)
            text = await response.text()
            for secret in ("private-api-key", "private-camera-path", "192.168.0.", "cover_url", "refresh_token"):
                self.assertNotIn(secret, text)
            self.assertIn("place", json.loads(text))
        self.assertTrue(s.viewing(c.VIEW_CAMERA))
        s.portal_until[c.VIEW_CAMERA] = time.monotonic() - 1
        self.assertFalse(s.viewing(c.VIEW_CAMERA))
        self.assertEqual(s.view_id, c.VIEW_HOME)
        self.assertIsNone(s.pending_app)
        self.assertIsNone(s.pending_touch)
        self.assertFalse(s.launcher_open)
        self.assertFalse(s.measure_now.is_set())
        self.assertFalse(s.traffic_wake.is_set())

    async def test_nonfinite_telemetry_is_valid_browser_json(self):
        self.s.speed_samples = [SpeedSample(time.time(), float("nan"), 4, float("inf"))]
        headers = await self.login()
        for view in (c.VIEW_HOME, c.VIEW_INTERNET):
            response = await self.client.get(f"/api/portal/{view}", headers=headers)
            self.assertEqual(response.status, 200)
            raw = await response.text()
            def invalid(token):
                self.fail(f"Not valid browser JSON: {token}")
            data = json.loads(raw, parse_constant=invalid)
            self.assertEqual(data["samples"][-1][1:3], [None, None])

    async def test_weekly_media_portal(self):
        from meteo_sk.state import MediaTitle
        from meteo_sk.services import cinema
        self.s.weekly_titles=[[MediaTitle("Exact film","2026",421,"7.8")],
                              [MediaTitle("Exact series","2025",421,"8.1")]]
        self.s.weekly_status=["",""];self.s.weekly_at=[time.time(),time.time()]
        h=await self.login()
        response=await self.client.get("/api/portal/15",headers=h)
        d=await response.json()
        self.assertEqual(d["weekly"]["charts"][1][0]["title"],"Exact series")
        self.assertEqual((await self.client.get("/api/portal/15/tmdb-logo")).status,401)
        logo=await self.client.get("/api/portal/15/tmdb-logo",headers=h)
        self.assertEqual(logo.status,200);self.assertEqual(logo.content_type,"image/png")
        self.assertEqual(Image.open(io.BytesIO(await logo.read())).size,(144,104))
        base="/api/portal/15/detail?period=week&series=1&index=0"
        self.assertEqual((await self.client.get(base+"&id=9",headers=h)).status,404)
        self.assertEqual((await self.client.get(base,headers=h)).status,400)
        self.assertEqual((await self.client.get(base+"&id=421")).status,401)
        with patch.object(cinema,"lookup",return_value={"title":"Exact series","imdb_url":"https://www.imdb.com/title/tt12345678/"}) as lookup:
            # Even if the visible list is refreshed/reordered, use its exact ID.
            response=await self.client.get(base+"&id=421",headers=h)
            self.assertEqual(response.status,200)
            self.assertEqual((await response.json())["imdb_url"],"https://www.imdb.com/title/tt12345678/")
            self.assertEqual(lookup.call_args.args[0].title,"Exact series")
            self.assertTrue(lookup.call_args.args[1])
        self.assertEqual((await self.client.post("/api/portal/15",headers=h,json={"action":"weekly_refresh"})).status,200)
        self.assertTrue(self.s.weekly_wake.is_set())

    async def test_48h_detail_when_metadata_unavailable(self):
        from meteo_sk.state import MediaTitle
        from meteo_sk.services import cinema
        self.s.media=([MediaTitle("Example","2026", seeders=42,leechers=0,
                                 video_quality="1080p",audio_quality="AAC")],[])
        h=await self.login()
        with patch.object(cinema,"lookup",side_effect=TimeoutError):
            r=await self.client.get("/api/portal/15/detail?series=0&index=0",headers=h)
            self.assertEqual(r.status,200)
            result=await r.json()
            self.assertEqual(result["release"],{"seeders":42,"leechers":0,"video":"1080p","audio":"AAC"})
            self.assertEqual(result["title"],"Example")
        with patch.object(cinema,"lookup",return_value={"title":"Example","imdb_rating":"7.9","source":"Cinemeta"}):
            result=await (await self.client.get("/api/portal/15/detail?series=0&index=0",headers=h)).json()
            self.assertEqual(result["imdb_rating"],"7.9")

    async def test_selected_flight_photo_is_private_and_on_demand(self):
        from meteo_sk.state import Flight
        from meteo_sk.services import flight_photos as fp
        self.s.demo=False
        plane=Flight(call="DEMO1",registration="N123AB",aircraft_type="A21N",lat=48.2,lon=17.1)
        self.s.flights.aircraft=[plane]
        key=fp.photo_key(plane)
        h=await self.login()
        base="/api/portal/4"
        page=await (await self.client.get(base,headers=h)).json()
        self.assertFalse(self.s.flights.photo_queue)
        self.assertEqual(page["planes"][0]["photo_key"],key)
        self.assertEqual((await self.client.post(base,headers=h,json={"action":"aircraft_photo","id":"f"*20})).status,400)
        self.assertEqual((await self.client.post(base,headers=h,json={"action":"aircraft_photo","id":key})).status,200)
        self.assertEqual(len(self.s.flights.photo_queue),1)
        url="/api/flight-photo/"+key
        self.assertEqual((await self.client.get(url,headers=h)).status,404)
        self.s.flights.photos[key]=fp.Photo(key,"ok",time.monotonic(),raw=b"photo fixture")
        self.assertEqual((await self.client.get(url)).status,401)
        self.assertEqual(await (await self.client.get(url,headers=h)).read(),b"photo fixture")
        self.assertEqual((await self.client.get("/api/flight-photo/bad",headers=h)).status,404)

    async def test_comics_portal(self):
        from meteo_sk.services.comics import Comic,image_data
        now=time.time()
        comic=Comic("a"*20,"Test <script>","https://xkcd.com/123/","https://imgs.xkcd.com/comics/test.png",now)
        self.s.comics.update(3,[comic])
        raw=io.BytesIO();Image.new("RGB",(80,90),"white").save(raw,"PNG")
        self.s.comics.images[comic.id]=image_data(raw.getvalue())
        image_url="/api/comics/"+comic.id
        self.assertEqual((await self.client.get(image_url)).status,401)
        h=await self.login()
        response=await self.client.get("/api/portal/30",headers=h)
        d=await response.json()
        self.assertEqual(len(d["comics"]),5)
        entry=d["comics"][3]["entries"][0]
        self.assertTrue(entry["ready"])
        self.assertNotIn("imgs.xkcd.com",json.dumps(d))
        original=await self.client.get(image_url,headers=h)
        self.assertEqual(original.status,200)
        self.assertEqual(original.content_type,"image/png")
        self.assertEqual(await original.read(),raw.getvalue())
        self.assertEqual((await self.client.get("/api/comics/"+ "b"*20,headers=h)).status,404)
        self.assertEqual((await self.client.post("/api/portal/30",headers=h,json={"action":"refresh"})).status,200)
        self.assertTrue(self.s.comics.refresh)

        from meteo_sk.services.notifications import publish_comics
        publish_comics(self.s,3,[comic],now)
        inbox="/api/portal/20"
        data=await (await self.client.get(inbox,headers=h)).json()
        item=data["notices"][0]
        self.assertEqual((item["target"],item["comic_source"],item["comic_id"],item["unread"]),(30,3,comic.id,True))
        self.assertEqual((await self.client.post(inbox,headers=h,json={"action":"read_comic","id":"b"*20})).status,404)
        self.assertEqual((await self.client.post(inbox,json={"action":"read_comic","id":comic.id})).status,403)
        self.assertEqual((await self.client.post(inbox,headers=h,json={"action":"read_comic","id":comic.id})).status,200)
        self.assertFalse(self.s.notices[0].unread)

    async def test_lan_portal(self):
        self.s.lan.attach(self.config_path.parent/"lan.json", False)
        base="/api/portal/29"
        self.assertEqual((await self.client.get(base)).status,401)
        h=await self.login()
        self.assertEqual((await self.client.post(base,headers=h,json={"action":"enable","enabled":True})).status,200)
        self.assertTrue(load_config(self.config_path).lan.enabled)
        self.s.lan.apply("test","192.168.10.0/24","192.168.10.1",[dict(ip="192.168.10.1",mac="00:11:22:33:44:55",hostname="",vendor="",icon="router",ms=1)])
        d=(await (await self.client.get(base,headers=h)).json())["lan"]
        self.assertEqual(d["online"],1)
        ident=d["devices"][0]["id"]
        payload={"action":"edit","id":ident,"name":"Router doma","icon":"router"}
        self.assertEqual((await self.client.post(base,headers=h,json=payload)).status,200)
        self.assertEqual((await self.client.post(base,headers=h,json={**payload,"icon":"invalid"})).status,400)
        self.assertEqual((await self.client.post(base,headers=h,json={"action":"reset_network"})).status,400)
        self.assertEqual((await self.client.post(base,headers=h,json={"action":"enable","enabled":False})).status,200)
        self.assertFalse(load_config(self.config_path).lan.enabled)
        self.assertEqual((await self.client.post(base,headers=h,json={"action":"reset_network"})).status,200)
        self.assertEqual(self.s.lan.snapshot()["devices"],[])

    async def test_boardgames_portal(self):
        h=await self.login()
        response=await self.client.get("/api/portal/25",headers=h)
        d=await response.json()
        self.assertEqual(len(d["boardgames"]),2)
        first=d["boardgames"][0][0]
        self.assertTrue(d["bgg"]["demo"])
        self.assertNotIn("thumb",first)
        r=await self.client.get(f"/api/portal/25/image?index={first['id']}",headers=h)
        self.assertEqual(r.status,200)
        Image.open(io.BytesIO(await r.read())).verify()
        self.assertEqual((await self.client.post("/api/portal/25",headers=h,json={"action":"details","id":first["id"]})).status,200)
        self.assertEqual((await self.client.post("/api/portal/25",headers=h,json={"action":"details","id":10})).status,404)
        self.assertEqual(self.s.view_id,c.VIEW_HOME)
        self.assertIsNone(self.s.bgg_selected)

    async def test_private_bgg_import_preview_and_persistence(self):
        self.s.demo=False
        self.s.bgg_configured=False
        base="/api/portal/25"
        preview={"action":"import_preview","tab":0,"titles":True,"text":"1. Alpha Bay\n2. Beta Park"}
        self.assertIn((await self.client.post(base,json=preview)).status,(401,403))
        h=await self.login()
        old=list(self.s.bgg_lists[0])
        r=await self.client.post(base,headers=h,json=preview)
        self.assertEqual(r.status,200)
        result=await r.json()
        self.assertEqual(self.s.bgg_lists[0],old)
        self.assertEqual(load_config(self.config_path).boardgames.hotness,"")
        self.assertTrue(result["games"][0]["local_title"])
        self.assertIn("q=Alpha+Bay",result["games"][0]["link"])
        r=await self.client.post(base,headers=h,json={"action":"import","tab":0,"text":result["text"]})
        self.assertEqual(r.status,200)
        self.assertEqual(load_config(self.config_path).boardgames.hotness,result["text"])
        self.assertTrue(load_config(self.config_path).boardgames.hotness_imported_at>0)
        data=await (await self.client.get(base,headers=h)).json()
        self.assertTrue(data["bgg"]["hot_manual"])
        self.assertEqual([g["title"] for g in data["boardgames"][0]],["Alpha Bay","Beta Park"])
        self.assertEqual((await self.client.post(base,headers=h,json={"action":"details","id":data["boardgames"][0][0]["id"]})).status,200)
        r=await self.client.post(base,headers=h,json={"action":"import","tab":1,"text":"42 | Harbor"})
        self.assertEqual(r.status,200)
        self.assertEqual(load_config(self.config_path).boardgames.bestsellers,"42 | Harbor")
        self.assertEqual((await self.client.post(base,headers=h,json={"action":"import","tab":2,"text":"1"})).status,400)
        self.assertEqual((await self.client.post(base,headers=h,json={"action":"import","tab":0,"text":"https://evil.test/boardgame/42"})).status,400)
        # Scoped display pairing has no permission to persist imports.
        headers={"X-Meteo":"1","Origin":f"https://127.0.0.1:{self.server.port}"}
        r=await self.client.post("/api/login",headers=headers,json={"password":"example-test-password","display":True})
        headers["Cookie"]=admin.COOKIE+"="+r.cookies[admin.COOKIE].value
        self.assertEqual((await self.client.post(base,headers=headers,json=preview)).status,403)
        self.assertEqual((await self.client.post(base,headers=headers,json={"action":"import","tab":0,"text":"42"})).status,403)

    async def test_chess_portal(self):
        h=await self.login()
        response=await self.client.get("/api/portal/26",headers=h)
        d=(await response.json())["chess"]
        self.assertTrue(d["available"])
        self.assertNotIn("solution",d)
        self.assertNotIn("moves",d)
        action={"action":"chess","kind":"square","id":d["id"],"revision":d["revision"],"value":59}
        self.assertEqual((await self.client.post("/api/portal/26",headers=h,json=action)).status,200)
        self.assertEqual((await self.client.post("/api/portal/26",headers=h,json=action)).status,409)
        self.assertEqual(self.s.chess.selected,59)
        self.assertEqual(self.s.view_id,c.VIEW_HOME)

    async def test_sokoban_portal(self):
        self.assertEqual((await self.client.get("/api/portal/27")).status,401)
        h=await self.login()
        response=await self.client.get("/api/portal/27",headers=h)
        d=(await response.json())["sokoban"]
        self.assertEqual(len(d["boxes"]),d["total"])
        self.assertNotIn("solution",d)
        action={"action":"sokoban","kind":"reset","id":d["id"],"revision":d["revision"]}
        self.assertEqual((await self.client.post("/api/portal/27",headers=h,json=action)).status,200)
        self.assertEqual((await self.client.post("/api/portal/27",headers=h,json=action)).status,409)
        updated=(await (await self.client.get("/api/portal/27",headers=h)).json())["sokoban"]
        self.assertEqual(updated["moves"],0)
        self.assertNotEqual(updated["revision"],d["revision"])
        self.assertEqual(self.s.view_id,c.VIEW_HOME)

    async def test_timelapse_portal(self):
        from meteo_sk.state import PrinterStatus
        self.s.timelapse.attach(self.config_path.parent/"test-clips",False)
        h=await self.login()
        base="/api/portal/28"
        self.assertEqual((await self.client.post(base,headers=h,json={"action":"recording","enabled":True})).status,200)
        self.assertTrue(load_config(self.config_path).printer_camera.timelapse_enabled)
        rec=self.s.timelapse
        ps=PrinterStatus(online=True,state="printing",filename="Synthetic print")
        now=1700000000.;mono=100.
        for n in range(3):
            ps.updated_at=now+n*40
            rec.tick(ps,Image.new("RGB",(480,320),(50+n*30,90,120)),mono+n*40,ps.updated_at,mono+n*40)
        ps.state="complete";ps.updated_at=now+81
        rec.tick(ps,Image.new("RGB",(480,320),(130,100,10)),mono+81,now+81,mono+81)
        self.assertTrue(rec.process_one())
        d=(await (await self.client.get(base,headers=h)).json())["timelapse"]
        job=d["jobs"][0];ident=job["id"];self.assertEqual(job["state"],"done")
        clip="/api/timelapse/"+ident+"/clip";poster="/api/timelapse/"+ident+"/poster"
        self.assertEqual((await self.client.get(clip)).status,401)
        self.assertEqual((await self.client.get(poster)).status,401)
        res=await self.client.get(poster,headers=h);self.assertEqual(res.status,200)
        Image.open(io.BytesIO(await res.read())).verify()
        res=await self.client.get(clip+"?download=1",headers={**h,"Range":"bytes=0-63"})
        self.assertEqual(res.status,206);self.assertEqual(len(await res.read()),64)
        self.assertIn("attachment",res.headers["Content-Disposition"])
        self.assertEqual((await self.client.get("/api/timelapse/invalid/clip",headers=h)).status,404)
        self.assertEqual((await self.client.post(base,headers={"Cookie":h["Cookie"]},json={"action":"delete_clip","id":ident})).status,403)
        self.assertEqual((await self.client.post(base,headers=h,json={"action":"delete_clip","id":ident})).status,200)
        self.assertEqual((await self.client.get(clip,headers=h)).status,404)
        self.assertEqual((await self.client.post(base,headers=h,json={"action":"recording","enabled":False})).status,200)
        self.assertFalse(load_config(self.config_path).printer_camera.timelapse_enabled)
        self.assertEqual(self.s.view_id,c.VIEW_HOME)

    async def test_custom_menu(self):
        headers = await self.login()
        r = await self.client.get("/api/portal", headers=headers)
        self.assertEqual((await r.json())["pages"][0][1], [c.VIEW_INTERNET, c.VIEW_HOME])
        for path in ("0", "0/image", "24/image?index=1", "-1", "100", "open"):
            self.assertEqual((await self.client.get("/api/portal/" + path, headers=headers)).status, 404)
        self.assertEqual((await self.client.get("/api/portal/2", headers=headers)).status, 200)
        page = await (await self.client.get("/api/portal/19", headers=headers)).json()
        self.assertNotIn("events", page)
        self.assertNotIn("routes", page)
        self.assertNotIn("album", page)
        self.assertEqual((await self.client.post("/api/portal/5", json={}, headers=headers)).status, 404)

    async def test_images_and_independent_navigation(self):
        h = await self.login()
        s = self.s
        raw = io.BytesIO()
        Image.new("RGB", (192, 300)).save(raw, "JPEG")
        ident = s.frame.add(raw.getvalue())
        for view in (0, 1, 6, 12, 13, 14, 17, 24):
            r = await self.client.get(f"/api/portal/{view}/image?index={ident}&lightning=0", headers=h)
            self.assertEqual(r.status, 200)
            self.assertEqual(r.content_type, "image/jpeg")
            Image.open(io.BytesIO(await r.read())).verify()
        self.assertTrue(s.show_lightning)
        self.assertEqual(s.radar_frame_idx, 0)
        self.assertIsNone(s.frame.mode.current)
        self.assertIsNone(s.pending_app)
        self.assertEqual(s.view_id, c.VIEW_HOME)

    async def test_controls(self):
        h = await self.login()

        async def send(view, expected, **payload):
            r = await self.client.post(f"/api/portal/{view}", json=payload, headers=h)
            self.assertEqual(r.status, expected)

        r = await self.client.post("/api/portal/16", json={"action": "measure"}, headers={"Cookie": h["Cookie"]})
        self.assertEqual(r.status, 403)
        await send(16, 400, action="open")
        await send(16, 200, action="measure")
        self.assertTrue(self.s.measure_now.is_set())
        await send(16, 409, action="measure")
        await send(6, 400, action="volume", level=True)
        await send(6, 400, action="volume", level=101)
        await send(6, 200, action="volume", level=40)
        self.assertEqual(self.s.spotify.target_vol, 40)
        self.assertTrue(self.s.spotify_cmd_event.is_set())
        plug = self.s.tapo.plugs[0]
        ident = portal.plug_id(plug)
        await send(5, 409, action="switch", id="old", on=False)
        await send(5, 200, action="switch", id=ident, on=False)
        await send(5, 409, action="switch", id=ident, on=False)
        self.assertTrue(plug.pending_cmd)
        self.assertFalse(plug.target_on)
        await send(20, 200, action="read")
        self.assertFalse(any(n.unread for n in self.s.notices))
        self.assertEqual(self.s.view_id, c.VIEW_HOME)
        self.assertIsNone(self.s.pending_app)

    async def test_air_history_is_bounded_and_only_in_air_view(self):
        headers = await self.login()
        self.s.air.history[5] = type(self.s.air.history[5])(
            self.s.air.history[5].stamp, None, 0, None)
        page = await (await self.client.get("/api/portal/11", headers=headers)).json()
        history = page["air"]["history"]
        self.assertEqual(len(history), 169)
        self.assertEqual(history[5][1:], [None, 0, None])
        self.assertEqual(history[-1][0], page["air"]["history_end"])
        self.assertLessEqual(history[-1][0], page["at"])
        home = await (await self.client.get("/api/portal/19", headers=headers)).json()
        self.assertNotIn("history", home["air"])
        self.assertEqual(self.s.view_id, c.VIEW_HOME)

    async def test_offline_and_history(self):
        headers = await self.login()
        self.s.routes.clear()
        data = await (await self.client.get("/api/portal/21", headers=headers)).json()
        self.assertEqual(len(data["routes"]), 4)
        self.assertTrue(all(not r["live"] and "cca" in r["tag"] for r in data["routes"]))
        now = time.time()
        self.s.speed_samples = [SpeedSample(now-(3000-i)*60, 2 if i == 34 else 60, 10, 4) for i in range(3000)]
        result = await (await self.client.get("/api/portal/16?hours=720", headers=headers)).json()
        self.assertLessEqual(len(result["samples"]), 1440)
        self.assertEqual(min(x[1] for x in result["samples"]), 2)
        result = await (await self.client.get("/api/portal/16?hours=1", headers=headers)).json()
        self.assertLessEqual(len(result["samples"]), 60)
        self.assertTrue(all(x[1] == 60 for x in result["samples"]))
