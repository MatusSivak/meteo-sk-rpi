import asyncio
import datetime as dt
import io
import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import ephem
from aiohttp.test_utils import AioHTTPTestCase
from PIL import Image

from meteo_sk import admin
from meteo_sk.constants import VIEW_CLOCK, VIEW_TAPO
from meteo_sk.config import load_config
from meteo_sk.hardware.touch import TouchEvent
from meteo_sk.services import cinema, connectivity, fuel, internet, orbit
from meteo_sk.state import AppState, MediaTitle, TapoPlug
from meteo_sk.ui.renderer import UIController


class ExtensionTests(unittest.TestCase):
    def test_custom_display(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "config.json"
            p.write_text('{"display":{"views":[18,17,17]}}')
            cfg = load_config(p)
            self.assertEqual(cfg.display.views, [18, 17])
            self.assertEqual(cfg.display.start_view, 18)
            s = AppState()
            ui = UIController(cfg.display, s)
            ui.render()
            ui.handle_event(TouchEvent("tap", 389, 303))
            self.assertEqual(s.fuel_weeks, 52)
            ui.handle_event(TouchEvent("swipe_left", 160, 160))
            self.assertTrue(s.orbit_wake.is_set())
            ui.switch_to_view(0)
            self.assertEqual(s.view_id, 17)
            ui.handle_event(TouchEvent("swipe_left", 160, 160))
            self.assertEqual(s.view_id, 18)

    def test_db_upgrade(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "old.db"
            db = sqlite3.connect(p)
            with db:
                db.execute("CREATE TABLE samples(at REAL PRIMARY KEY, mbps REAL, ttfb INTEGER)")
                db.execute("INSERT INTO samples VALUES(?,?,?)", (time.time() - 60, 20, 85))
            db.close()
            sample = internet.history(p)[0]
            self.assertEqual(sample.mbps, 20)
            self.assertIsNone(sample.upload)

    def test_outage_observed_only(self):
        rows = [(0, True), (60, False), (120, False), (180, True), (3600, True)]
        result = connectivity.summarize(rows, 3660)
        self.assertEqual(result["down"], 120)
        self.assertEqual(result["outages"], 1)
        self.assertEqual(result["observed"], 305)
        self.assertAlmostEqual(result["uptime"], 100 * 185 / 305)

    @patch.object(connectivity, "external_reachable", return_value=False)
    @patch.object(connectivity, "ping")
    def test_probe(self, ping, tcp):
        ping.return_value = [12, 15, 14]
        result = connectivity.probe()
        self.assertEqual(result["loss"], 25)
        self.assertEqual(result["jitter"], 2)
        ping.side_effect = [[], [1]]
        self.assertEqual(connectivity.probe()["status"], "Internet nedostupný")
        tcp.return_value = True
        ping.side_effect = [[]]
        self.assertTrue(connectivity.probe()["online"])

    @patch.object(cinema, "get_json")
    def test_localization(self, get):
        get.side_effect = [
            {"results": [{"title": "Test", "release_date": "2020-03-05", "id": 9}]},
            {
                "title": "Test",
                "genres": [],
                "translations": {"translations": [{"iso_639_1": "cs", "data": {"overview": "Příběh"}}]},
                "watch/providers": {"results": {"SK": {"flatrate": [{"provider_name": "Test SK"}]}}},
                "videos": {"results": [{"site": "YouTube", "type": "Trailer", "key": "_test123456"}]},
                "vote_count": 4,
                "vote_average": 7.7,
            },
        ]
        data = cinema.prepare(cinema.from_tmdb(MediaTitle("Test", "2020"), False, "example"))
        self.assertEqual((data["desc"], data["providers"], data["rating"]), ("Příběh", ["Test SK"], "7.7"))
        self.assertIsNotNone(data["qr"])
        self.assertLessEqual(data["qr"].height, 222)
        self.assertEqual(get.call_args.kwargs["language"], "sk-SK")

    def test_yesterday(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / ".media-history.json"
            prev = [["test"], []]
            p.write_text(json.dumps({(dt.date.today() - dt.timedelta(days=1)).isoformat(): prev}))
            state = AppState()
            state.media = ([MediaTitle("ABC")], [])
            for _ in range(2):
                cinema.remember_chart(p, state)
                self.assertEqual(state.previous_chart, prev)
                self.assertEqual(json.loads(p.read_text())[dt.date.today().isoformat()], [["abc"], []])

    @patch.object(fuel, "urlopen")
    def test_prices(self, get):
        get.return_value = io.BytesIO(b'{"d":["2024-01-08","2024-01-01"],"p":[1.52,1.51],"g":[1.59,1.60]}')
        self.assertEqual(fuel.prices()[-1], (dt.date(2024, 1, 8), 1.52, 1.59))
        get.return_value = io.BytesIO(b'{"d":[],"p":[1.3],"g":[]}')
        with self.assertRaises(ValueError):
            fuel.prices()

    @patch.object(orbit, "urlopen")
    def test_iss_when_starlink_unavailable(self, get):
        data = {
            "line1": "1 25544U 98067A   26362.66833197  .00006687  00000+0  12486-3 0  9992",
            "line2": "2 25544  51.6325  57.4853 0006473 177.5750 182.5272 15.50035822601902",
        }
        get.side_effect = [io.BytesIO(json.dumps(data).encode()), OSError()]
        now = ephem.Date("2026/12/29 15:00:00")
        with patch.object(ephem, "now", return_value=now):
            (sat,) = orbit.elements({"44714"})
        args = sat, 48.0439, 17.2533, now
        self.assertEqual(len(orbit.position(*args)["path"]), 101)
        event = orbit.visible_pass(*args)
        self.assertGreaterEqual(event[2], 10)
        self.assertGreater(event[1], 0)
        with self.assertRaises(ValueError):
            orbit.position(sat, 48, 17, now + 15)


class AdminTest(AioHTTPTestCase):
    async def get_application(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.p = Path(temp.name) / "config.json"
        self.p.write_text('{"camera":{"password":"secret-camera"},"media":{"tmdb_key":"secret-api"}}')
        with patch("getpass.getpass", return_value="example-test-password"), patch("builtins.print"):
            admin.setup(self.p)
        self.s = AppState()
        self.display = load_config(self.p).display
        return admin.application(self.p, self.s, self.display)

    async def test_live_touch(self):
        ui = UIController(self.display, self.s)
        headers = {"X-Meteo": "1", "Origin": f"https://127.0.0.1:{self.server.port}"}
        r = await self.client.post("/api/login", headers=headers, json={"password": "example-test-password"})
        headers["Cookie"] = admin.COOKIE + "=" + r.cookies[admin.COOKIE].value
        ui.publish_screen(ui.render())
        r = await self.client.get("/api/screen.jpg", headers=headers)
        action = dict(kind="tap", x=75, y=55, controls=int(r.headers["X-Controls"]))
        url = "/api/screen.jpg?after=" + r.headers["X-Frame"]
        self.assertEqual((await self.client.get(url, headers=headers)).status, 204)
        self.assertEqual((await self.client.post("/api/touch", headers={**headers, "Origin": "https://example.com"},
                                                 json=action)).status, 403)

        async def send(**changes):
            return await self.client.post("/api/touch", headers=headers, json={**action, **changes})

        for bad in (dict(x=-1), dict(y=320), dict(x=480), dict(x=True), dict(y=1.5),
                    dict(kind="key"), dict(kind="down"), dict(controls=False)):
            self.assertEqual((await send(**bad)).status, 400)
        self.assertIsNone(self.s.pending_touch)

        async def enqueue(**changes):
            request = asyncio.create_task(send(**changes))
            for _ in range(100):
                await asyncio.sleep(.005)
                if self.s.pending_touch:
                    return request
            self.fail("Gesture did not reach the display loop")

        # A new clock frame without new controls still accepts taps.
        ui.publish_screen(ui.render())
        self.assertEqual(self.s.controls_id, action["controls"])
        request = await enqueue()
        self.assertEqual((await send()).status, 409)
        ack = ui.handle_inputs([])
        self.assertEqual(self.s.view_id, VIEW_CLOCK)
        self.assertFalse(request.done())
        ui.publish_screen(ui.render(), interacted=True)
        ack.set_result(True)
        r = await request
        self.assertEqual(r.status, 200)
        self.assertEqual(Image.open(io.BytesIO(await r.read())).size, (480, 320))
        self.assertEqual(int(r.headers["X-Controls"]), self.s.controls_id)
        self.assertEqual((await send()).status, 409)

        request = await enqueue(controls=self.s.controls_id, kind="swipe_left", x=479, y=319)
        self.assertIsNone(ui.handle_inputs([TouchEvent("swipe_down")]))
        self.assertTrue(self.s.launcher_open)
        self.assertEqual((await request).status, 409)

        # A tap queued during rendering must not land on the newly presented menu.
        request = await enqueue(controls=self.s.controls_id)
        ui.publish_screen(ui.render())
        self.assertIsNone(ui.handle_inputs([]))
        self.assertEqual((await request).status, 409)

        ui.switch_to_view(VIEW_TAPO)
        self.s.tapo.plugs = [TapoPlug(ip="192.168.0.4")]
        ui.publish_screen(ui.render())
        request = await enqueue(controls=self.s.controls_id, x=100, y=120)
        self.s.tapo.plugs[0].ip = "192.168.0.5"
        self.assertIsNone(ui.handle_inputs([]))
        self.assertEqual((await request).status, 409)
        self.assertFalse(self.s.tapo.plugs[0].pending_cmd)

    async def test_browser_password_manager_form(self):
        origin={"Origin":f"https://127.0.0.1:{self.server.port}"}
        login={"username":"meteo","password":"example-test-password","return_to":"/portal#26"}
        # Normal browser form is visible before JS and has stable autofill attributes.
        page=await self.client.get("/")
        html=await page.text()
        self.assertIn('method="post" action="/login" autocomplete="on">',html)
        self.assertIn('name="username"',html)
        self.assertIn('autocomplete="username"',html)
        self.assertIn('name="password" type="password" autocomplete="current-password"',html)
        self.assertNotIn("$('login').onsubmit",html)
        self.assertEqual((await self.client.post("/login",data=login)).status,403)
        self.assertEqual((await self.client.post("/login",headers={"Origin":"https://evil.example"},data=login)).status,403)
        self.assertEqual((await self.client.post("/login",headers=origin,json=login)).status,403)
        for target in ("https://evil.example","//evil.example","/api/settings","/portal#abc","/portal?redirect=https://evil.example"):
            self.assertEqual((await self.client.post("/login",headers=origin,data={**login,"return_to":target})).status,400)
        wrong=await self.client.post("/login",headers=origin,data={**login,"password":"incorrect123"},allow_redirects=False)
        self.assertEqual(wrong.status,401)
        message=await wrong.text()
        self.assertIn("Nesprávne heslo.",message)
        self.assertIn('id="loginReturn" value="/portal#26"',message)
        self.assertNotIn("incorrect123",message)
        self.assertNotIn(admin.COOKIE,wrong.cookies)
        self.assertEqual(wrong.headers["Cache-Control"],"no-store")
        result=await self.client.post("/login",headers=origin,data=login,allow_redirects=False)
        self.assertEqual(result.status,303)
        self.assertEqual(result.headers["Location"],"/portal#26")
        cookie=result.cookies[admin.COOKIE]
        self.assertTrue(cookie["secure"] and cookie["httponly"])
        self.assertEqual(cookie["samesite"],"Strict")
        self.assertEqual(cookie["max-age"],"3600")
        authenticated={"Cookie":admin.COOKIE+"="+cookie.value}
        self.assertEqual((await self.client.get("/api/settings",headers=authenticated)).status,200)
        page=await self.client.get("/",headers=authenticated)
        self.assertIn('autocomplete="on" hidden>',await page.text())
        # Other mutations still require the JSON content type and X-Meteo header.
        self.assertEqual((await self.client.post("/api/settings",headers={**origin,**authenticated},data={})).status,403)

    async def test_browser_and_json_share_login_attempt_limit(self):
        origin={"Origin":f"https://127.0.0.1:{self.server.port}"}
        with patch("meteo_sk.admin.digest",return_value=b"wrong-digest"):
            for i in range(3):
                response=await self.client.post("/login",headers=origin,data={"password":"bad-password-1","return_to":"/"})
                self.assertEqual(response.status,401)
                response=await self.client.post("/api/login",headers={**origin,"X-Meteo":"1"},json={"password":"bad-password-1"})
                self.assertEqual(response.status,401)
            response=await self.client.post("/login",headers=origin,data={"password":"bad-password-1","return_to":"/"})
            self.assertEqual(response.status,429)
            self.assertIn("Priveľa pokusov.",await response.text())
            self.assertEqual((await self.client.post("/api/login",headers={**origin,"X-Meteo":"1"},json={"password":"bad-password-1"})).status,429)

    async def test_access_control(self):
        self.assertFalse(admin.local("8.8.8.8"))
        self.assertTrue(admin.local("192.168.10.13"))
        for endpoint in ("open","shows","update","touch"):
            anonymous={"X-Meteo":"1","Origin":f"https://127.0.0.1:{self.server.port}"}
            self.assertEqual((await self.client.post("/api/"+endpoint,headers=anonymous,json={})).status,401)
        for endpoint in ("settings", "screen.jpg", "status"):
            self.assertEqual((await self.client.get("/api/" + endpoint)).status, 401)
        headers = {"X-Meteo": "1", "Origin": f"https://127.0.0.1:{self.server.port}"}
        login = {"password": "example-test-password"}
        self.assertEqual((await self.client.post("/api/login", json=login)).status, 403)
        self.assertEqual(
            (await self.client.post("/api/login", headers=headers, json={"password": "incorrect123"})).status,
            401,
        )
        r = await self.client.post("/api/login", headers=headers, json=login)
        self.assertEqual(r.status, 200)
        cookie = r.cookies[admin.COOKIE]
        self.assertTrue(cookie["secure"] and cookie["httponly"])
        headers["Cookie"] = admin.COOKIE + "=" + cookie.value
        r = await self.client.get("/api/settings", headers=headers)
        self.assertEqual(r.status, 200)
        self.assertNotIn("secret-", await r.text())
        values = (await r.json())["values"]
        self.assertEqual((await self.client.post("/api/open",headers=headers,json={"id":4})).status,200)
        self.assertEqual(self.s.pending_app,4)
        self.assertEqual((await self.client.post("/api/open",headers=headers,json={"id":999})).status,400)
        self.assertEqual((await self.client.post("/api/update",headers=headers,json={"action":"shell"})).status,400)
        values["media.shows"]=[{"id":123,"name":"Test"}]
        values["traffic.arrival"]="09:00"
        for invalid in [
            {"camera.password": "new"},
            {"internet.upload_mib": 17},
            {"display.views": [2, 2]},
            {"display.views": []},
            {"display.start_view": True},
            {"admin.enabled": False},
        ]:
            r = await self.client.post("/api/settings", headers=headers, json={**values, **invalid})
            self.assertEqual(r.status, 400)
        values["display.views"] = [18, 2]
        values["display.start_view"] = 2
        values["display.auto_night_dim"] = False
        values["display.day_brightness"] = 83
        r = await self.client.post("/api/settings", headers=headers, json=values)
        self.assertEqual(r.status, 200)
        self.assertFalse(self.display.auto_night_dim)
        self.assertFalse(load_config(self.p).display.auto_night_dim)
        self.assertEqual(self.display.day_brightness, 83)
        self.assertEqual(load_config(self.p).media.tmdb_key, "secret-api")
        self.assertEqual(load_config(self.p).camera.password, "secret-camera")
        self.assertEqual(load_config(self.p).display.views, [18, 2])
        self.assertEqual(self.p.stat().st_mode & 0o777, 0o600)
        self.s.screen = Image.new("RGB", (480, 320))
        r = await self.client.get("/api/screen.jpg", headers=headers)
        self.assertEqual(Image.open(io.BytesIO(await r.read())).size, (480, 320))
        await self.client.post("/api/logout", headers=headers, json={})
        self.assertEqual((await self.client.get("/api/status", headers=headers)).status, 401)
