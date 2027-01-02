"""Authenticated, phone-native dashboard. Reading a page never navigates the Pi."""
import asyncio
import base64
import copy
from dataclasses import asdict
import datetime as dt
import hashlib
import io
import json
import math
from pathlib import Path
import re
import time

from aiohttp import web
from PIL import Image

from . import constants as c
from .config import load_config, merge
from .presentation import home_priorities, view_freshness, freshness
from .services import cinema, commute, weather, boardgames, weekly, ihrysko, tvguide
from .services.media import release_metadata
from .services.local_info import upcoming_week
from .services.frame import STORAGE_ERRORS
from .services.waste import yard_hours
from .services.flights import get_cached_route, observed_track, prediction
from .services import flight_photos
from .services import markets, fuel


def strict_json(value):
    """JSON parsers on phones reject Python NaN and Infinity. Missing
    telemetry is null, never a made-up replacement number."""
    def clean(item):
        if isinstance(item, float) and not math.isfinite(item):
            return None
        if isinstance(item, dict):
            return {k: clean(v) for k, v in item.items()}
        if isinstance(item, (list, tuple)):
            return [clean(v) for v in item]
        return item
    return json.dumps(clean(value), allow_nan=False)


def fields(obj, names):
    return {k: getattr(obj, k) for k in names.split()}


def plug_id(p):
    # A stale switch must not address a different socket after rediscovery.
    return hashlib.sha256(repr((p.mac, p.ip, p.name)).encode()).hexdigest()[:24]


def watch(s, view):
    signals = {
        c.VIEW_CAMERA: s.cam_wake, c.VIEW_PRINTER_CAM: s.printer_cam_wake,
        c.VIEW_FLIGHTS: s.force_flight_refresh, c.VIEW_ORBIT: s.orbit_wake,
        c.VIEW_SPOTIFY: s.force_spotify_refresh, c.VIEW_TAPO: s.force_tapo_refresh,
    }
    if view == c.VIEW_TV:
        s.portal_until[view] = time.monotonic() + 35
    if view in signals:
        if not s.viewing(view):
            signals[view].set()
        s.portal_until[view] = time.monotonic() + 15


def series(samples, cutoff):
    # Keep both extrema per bucket, even with one-minute samples for 30 days.
    start = len(samples)
    while start and samples[start-1].at >= cutoff:
        start -= 1
    window = samples[start:]
    if len(window) <= 1200:
        return window
    step = (len(window) + 239) // 240
    result = []
    for i in range(0, len(window), step):
        group = window[i:i+step]
        picks = {0, len(group)-1}
        for name in ("mbps", "upload"):
            values = [(getattr(s, name), j) for j, s in enumerate(group) if getattr(s, name) is not None]
            if values:
                picks.update((min(values)[1], max(values)[1]))
        result.extend(group[j] for j in sorted(picks))
    return result


def overview(s, view, enabled, hours=24):
    now = time.time()
    date = dt.datetime.fromtimestamp(now, commute.LOCAL)
    data = dict(at=now, place=s.place_name)
    home = view == c.VIEW_HOME
    data["freshness"] = view_freshness(s, view, now)
    if home:
        data["priorities"] = home_priorities(s, enabled, now)

    def wants(*ids):
        return view in ids or (home and any(v in enabled for v in ids))

    if home or view in (c.VIEW_CLOCK, c.VIEW_WEATHER, c.VIEW_HOURLY, c.VIEW_DAILY):
        fc = s.forecast
        if fc.valid:
            data["weather"] = dict(
                **fields(fc, "temp feels_like humidity wind_kmh pressure rain_mm wmo is_day sunrise sunset updated_at"),
                label=c.wmo_label_sk(fc.wmo, fc.is_day), wind=c.wind_dir_sk(fc.wind_deg),
                hours=[dict(**asdict(x), label=c.wmo_label_sk(x.wmo)) for x in fc.hours[:12]],
                days=[dict(**asdict(x), label=c.wmo_label_sk(x.wmo)) for x in fc.days[:5]],
            )
        if s.alert.valid and s.alert.level and 0 <= now - s.alert.updated_at < 7200:
            data["warning"] = fields(s.alert, "level event until")
        data["nameday"] = c.get_meniny_sk(date.month, date.day)
        data["moon"] = weather.moon_phase_info(now)[1:]
    if wants(c.VIEW_AIR, c.VIEW_WEATHER) and s.air.valid:
        data["air"] = dict(**fields(s.air, "aqi pm25 pm10 uv o3 no2 pollen_max pollen_kind updated_at"),
                           label=c.aqi_info_sk(s.air.aqi)[0])
        if view == c.VIEW_AIR:
            aq = s.air
            data["air"].update(history_end=aq.history_end, stale=bool(aq.error),
                               history=[(p.stamp, p.aqi, p.pm25, p.pm10)
                                        for p in aq.history[-169:]])
    if wants(c.VIEW_INBOX):
        data["notices"] = [asdict(n) for n in s.notices]
    if wants(c.VIEW_WASTE):
        data["waste"] = [dict(name=c.WASTE_KINDS[e.kind][0], date=dt.date(e.year, e.month, e.day).isoformat())
                         for e in s.waste.events]
        data["cycle"] = 28 if s.waste.zko_28d else 14
        if view == c.VIEW_WASTE:
            data["yard"] = yard_hours(date)
    if wants(c.VIEW_CALENDAR):
        data["events"] = [fields(e, "summary start_ts end_ts location all_day")
                          for e in s.calendar.events if e.end_ts > now][:3 if home else 150]
        data["calendarReady"] = s.calendar.configured
    if wants(c.VIEW_TRAFFIC):
        trips = commute.snapshot(s.routes, now)
        data["routes"] = [dict(**asdict(commute.route_card(r, t)), city=r.city, via=r.via,
                               live=t.at is not None, minutes=t.minutes) for r, t in trips.items()]
        if s.commute.plan:
            route, trip, leave = commute.departure(s.commute, trips, date)
            data["plan"] = dict(city=route.city, via=route.via, arrival=s.commute.arrival,
                                leave=leave, duration=trip.duration_label, buffer=s.commute.buffer)
        if not home:
            data["roads"] = [asdict(r) for r in s.road_reports]
            data["roadsAt"] = s.roads_at
    if wants(c.VIEW_INTERNET):
        data["net"] = dict(s.net_stats)
        data["measuring"] = s.measuring
        data["internet"] = s.internet_enabled
        samples = s.speed_samples[-24:] if home else series(s.speed_samples, now - hours * 3600)
        data["samples"] = [(round(x.at), round(x.mbps, 2) if x.mbps is not None else None,
                            round(x.upload, 2) if x.upload is not None else None, x.ttfb) for x in samples]
    if view in (c.VIEW_CAMERA,c.VIEW_PRINTER_CAM):
        camera = s.camera if view==c.VIEW_CAMERA else s.printer_camera
        frame=camera.portal_frame_img or camera.frame_img
        data["cameraSize"]=list(frame.size) if frame is not None else None
    if wants(c.VIEW_PRINTER_CAM):
        data["printer"] = fields(s.printer_status, "online model state filename progress time_left_s "
                                 "layer total_layers nozzle_temp bed_temp")
    if wants(c.VIEW_TONIGHT):
        data["tonight"] = [[asdict(x) for x in group] for group in s.tonight]
        data["notes"] = list(s.tonight_notes)
    if view == c.VIEW_RELEASES:
        data["releases"] = [[asdict(x) for x in group] for group in
                            [upcoming_week(s.releases[0],date.date()),s.releases[1]]]
        data["release_errors"] = list(s.release_errors)
        for tab in range(2):
            if s.release_times[tab] and now-s.release_times[tab]>86400:
                data["releases"][tab]=[]
                data["release_errors"][tab]="Údaje sú neaktuálne"
    if view in (c.VIEW_TIMELAPSE,c.VIEW_PRINTER_CAM):
        tl=s.timelapse.snapshot()
        data["timelapse"] = tl if view==c.VIEW_TIMELAPSE else {k:tl[k] for k in ("enabled","status","active")}
    if view == c.VIEW_TV:
        data["tv"] = tvguide.snapshot(s,now)
    if view == c.VIEW_COMICS:
        data["comics"] = s.comics.snapshot()
    if view == c.VIEW_LAN:
        data["lan"] = s.lan.snapshot()
    if view == c.VIEW_PARKING:
        data["parking"] = s.parking.snapshot()
    if view == c.VIEW_NONOGRAM:
        data["nonogram"] = s.nonogram.snapshot()
    if view == c.VIEW_SOKOBAN:
        data["sokoban"] = s.sokoban.snapshot()
    if view == c.VIEW_HASHI:
        data["hashi"] = s.hashi.snapshot()
    if view == c.VIEW_CHESS:
        data["chess"] = dict(s.chess.snapshot(),demo=s.demo)
    if view == c.VIEW_BGG:
        data["ihrysko"] = ihrysko.public(s)
        data["boardgames"] = [[boardgames.public_game(s.bgg_games[i],s.bgg_covers) for i in ids if i in s.bgg_games] for ids in s.bgg_lists]
        data["bgg"] = dict(configured=s.bgg_configured,status=s.bgg_status,hot_at=s.bgg_at,best_at=s.bgg_imported_at,hot_manual=s.bgg_hot_manual,demo=s.demo)
    if view == c.VIEW_MEDIA:
        data["chart"] = [[asdict(x) for x in group] for group in s.media]
        data["previous"] = s.previous_chart
        data["weekly"] = dict(charts=[[asdict(x) for x in group] for group in s.weekly_titles],
                              at=list(s.weekly_at),status=list(s.weekly_status),configured=s.weekly_configured,
                              freshness=[dict(text="Ukážka",tone="muted") if s.demo else freshness(s.weekly_at[i],now,weekly.MAX_AGE,bool(s.weekly_status[i])) for i in range(2)],
                              imdb_charts=list(weekly.IMDB_CHARTS),demo=s.demo)
    if view == c.VIEW_FUEL:
        data["fuel"] = [(day.isoformat(), petrol, diesel) for day, petrol, diesel in s.fuel_data]
        data["markets"] = markets.snapshot(s.market_prices, s.market_errors, s.demo, now)
        data["marketHistory"] = markets.historical_snapshot(s.market_history,s.market_history_errors,s.demo,now)
        data["marketHistory"].update(fuel.historical_snapshot(s.fuel_data,s.fuel_error,s.demo,now))
    if view == c.VIEW_FLIGHTS:
        f = s.flights
        data["range"] = c.FLIGHT_RANGES_KM[f.range_idx % 3]
        data["center"] = (s.home_lat, s.home_lon) if s.located else (48.1486, 17.1077)
        data["age"] = round(time.monotonic() - f.updated_at) if f.valid else None
        data["planes"] = []
        measured_now = time.monotonic()
        for plane in f.aircraft:
            route = get_cached_route(s, plane.call)
            data["planes"].append(dict(**asdict(plane),
                route=fields(route, "origin dest airline via_airport") if route and route.found else None,
                observed=observed_track(s, plane, measured_now), predicted=prediction(plane, measured_now),
                photo_key=flight_photos.photo_key(plane),photo=flight_photos.public(f.photos.get(flight_photos.photo_key(plane)))))
    if view == c.VIEW_TAPO:
        data["plugs"] = [dict(id=plug_id(p), name=p.name, model=p.model, online=p.online,
                              on=p.target_on if p.pending_cmd else p.is_on, pending=p.pending_cmd)
                         for p in s.tapo.plugs]
    if view == c.VIEW_SPOTIFY:
        sp = s.spotify
        data["music"] = dict(**fields(sp, "configured active playing track artist album device "
                                      "volume shuffle progress_ms duration_ms"), cover=sp.cover_img is not None)
    if view in (c.VIEW_CAMERA, c.VIEW_PRINTER_CAM):
        cam = s.camera if view == c.VIEW_CAMERA else s.printer_camera
        data["camera"] = cam.frame_img is not None
        data["camera_fps"] = cam.fps
    if view in (c.VIEW_RADAR_LOCAL, c.VIEW_RADAR_SK):
        data["frames"] = [f.stamp for f in s.radar.frames] if view == c.VIEW_RADAR_SK or s.located else []
        data["rainFrames"] = [f.stamp for f in s.radar.precip_frames] if view == c.VIEW_RADAR_SK or s.located else []
        data["rainFreshness"] = freshness(data["rainFrames"][0] if data["rainFrames"] else 0, now, 1200, s.radar.precip_error)
    if view == c.VIEW_SATELLITE:
        data["satellite"] = s.radar.satellite_at if s.radar.satellite_img is not None else None
    if view == c.VIEW_ORBIT:
        data["sat"] = s.orbit_names[s.orbit_index]
        if s.orbit_data:
            data["orbit"] = {k: s.orbit_data[k] for k in ("height", "speed", "pass", "distance")}
    if view == c.VIEW_FRAME or (home and c.VIEW_FRAME in enabled and s.frame.mode.widget):
        data["album"] = s.frame.status()
    return data


def jpeg(image):
    buffer = io.BytesIO()
    image.convert("RGB").save(buffer, "JPEG", quality=89)
    return buffer.getvalue()


def picture(s, view, index, lightning, hd=1, product="cmax"):
    if hd > 1 and view in (c.VIEW_RADAR_LOCAL, c.VIEW_RADAR_SK):
        from .ui.views.radar_view import render_portal_radar
        return jpeg(render_portal_radar(s,index,lightning,view==c.VIEW_RADAR_LOCAL,hd,product))
    with s.lock:
        if view == c.VIEW_CAMERA:
            image = s.camera.portal_frame_img or s.camera.frame_img
        elif view == c.VIEW_PRINTER_CAM:
            image = s.printer_camera.portal_frame_img or s.printer_camera.frame_img
        elif view == c.VIEW_BGG:
            image = s.bgg_covers.get(index) if index in s.bgg_lists[0]+s.bgg_lists[1] else None
        elif view == c.VIEW_SATELLITE:
            image = s.radar.satellite_img
        elif view == c.VIEW_SPOTIFY:
            image = s.spotify.cover_img
        elif view in (c.VIEW_RADAR_LOCAL, c.VIEW_RADAR_SK, c.VIEW_ORBIT):
            # Reuse the map projections with private playback and layer settings.
            snap = copy.copy(s)
            snap.radar_frame_idx = index
            snap.radar_selected_stamp = None
            snap.radar_product = product
            snap.show_lightning = lightning
            image = Image.new("RGBA", (c.SCREEN_W, c.SCREEN_H))
        else:
            raise web.HTTPNotFound()
    if image is None:
        raise web.HTTPNotFound()
    if view in (c.VIEW_RADAR_LOCAL, c.VIEW_RADAR_SK):
        from .ui.views.radar_view import render_radar
        image.info["portal_map"] = True
        render_radar(image, snap, [], local=view == c.VIEW_RADAR_LOCAL)
        image = image.crop((0, 0, 480, 284))
    if view == c.VIEW_ORBIT:
        from .ui.views.orbit_view import render_orbit
        render_orbit(image, snap, [])
        image = image.crop((0, 40, 480, 211))
    return jpeg(image)


def command(s, view, data):
    action = data.get("action")
    if view == c.VIEW_FLIGHTS and action == "aircraft_photo":
        key=data.get("id","")
        plane=next((p for p in s.flights.aircraft if key and key==flight_photos.photo_key(p)),None)
        if plane is None or s.demo or not flight_photos.request(s,plane):
            raise web.HTTPBadRequest()
    elif view == c.VIEW_MEDIA and action == "weekly_refresh":
        weekly.request(s)
    elif view == c.VIEW_COMICS and action == "refresh":
        s.comics.refresh_request()
    elif view == c.VIEW_TIMELAPSE and action in ("delete_clip","retry_clip"):
        try:
            if action=="delete_clip":s.timelapse.delete(data.get("id"))
            else:s.timelapse.retry(data.get("id"))
        except (ValueError,OSError):
            raise web.HTTPBadRequest()
    elif view == c.VIEW_LAN and action in ("scan", "edit", "ack", "reset_network"):
        try:
            if action=="scan":s.lan.request()
            elif action=="edit":s.lan.edit(data.get("id"),data.get("name"),data.get("icon"))
            elif action=="ack":s.lan.acknowledge()
            else:s.lan.reset_network()
        except (ValueError,TypeError,OSError):
            raise web.HTTPBadRequest()
    elif view == c.VIEW_PARKING and action == "parking":
        snapshot=s.parking.snapshot()
        kind=data.get("kind");value=data.get("value")
        if data.get("id")!=snapshot["id"] or type(data.get("revision")) is not int or data["revision"]!=snapshot["revision"]:
            raise web.HTTPConflict()
        if kind not in ("cell","move","undo","reset"):
            raise web.HTTPBadRequest()
        if kind=="cell" and (type(value) is not int or not 0<=value<36):
            raise web.HTTPBadRequest()
        if kind=="move" and (type(value) is not str or value not in ("u","d","l","r")):
            raise web.HTTPBadRequest()
        s.parking.command(kind,value)
    elif view == c.VIEW_HASHI and action == "hashi":
        snapshot=s.hashi.snapshot()
        kind=data.get("kind");value=data.get("value")
        if data.get("id")!=snapshot["id"] or type(data.get("revision")) is not int or data["revision"]!=snapshot["revision"]:
            raise web.HTTPConflict()
        if kind not in ("island","undo","reset"):
            raise web.HTTPBadRequest()
        if kind=="island" and (type(value) is not int or value not in s.hashi.nodes):
            raise web.HTTPBadRequest()
        s.hashi.command(kind,value)
    elif view == c.VIEW_NONOGRAM and action == "nonogram":
        snapshot=s.nonogram.snapshot()
        kind=data.get("kind");value=data.get("value")
        if data.get("id")!=snapshot["id"] or type(data.get("revision")) is not int or data["revision"]!=snapshot["revision"]:
            raise web.HTTPConflict()
        if kind not in ("cell","mode","undo","reset"):
            raise web.HTTPBadRequest()
        if kind=="cell" and (type(value) is not int or not 0<=value<25):
            raise web.HTTPBadRequest()
        if kind=="mode" and (type(value) is not int or value not in (1,2)):
            raise web.HTTPBadRequest()
        s.nonogram.command(kind,value)
    elif view == c.VIEW_SOKOBAN and action == "sokoban":
        snapshot=s.sokoban.snapshot()
        kind=data.get("kind");value=data.get("value")
        if data.get("id")!=snapshot["id"] or type(data.get("revision")) is not int or data["revision"]!=snapshot["revision"]:
            raise web.HTTPConflict()
        if kind not in ("cell","move","undo","reset"):
            raise web.HTTPBadRequest()
        if kind=="cell" and (type(value) is not int or not 0<=value<49):
            raise web.HTTPBadRequest()
        if kind=="move" and (type(value) is not str or value not in ("u","d","l","r")):
            raise web.HTTPBadRequest()
        s.sokoban.command(kind,value)
    elif view == c.VIEW_CHESS and action == "chess":
        snapshot=s.chess.snapshot()
        kind=data.get("kind");value=data.get("value")
        if not snapshot.get("available") or data.get("id")!=snapshot["id"] or type(data.get("revision")) is not int or data["revision"]!=snapshot["revision"]:
            raise web.HTTPConflict()
        if kind not in ("square","promote","hint","reveal","reset"):
            raise web.HTTPBadRequest()
        if kind=="square" and (type(value) is not int or not 0<=value<64):
            raise web.HTTPBadRequest()
        if kind=="promote" and value not in snapshot["promotions"]:
            raise web.HTTPBadRequest()
        s.chess.command(kind,value);s.chess_wake.set()
    elif view == c.VIEW_BGG and action == "details":
        ident=data.get("id")
        if type(ident) is not int or not boardgames.request(s,ident):
            raise web.HTTPNotFound()
    elif view == c.VIEW_INBOX and action == "read_comic":
        ident = data.get("id")
        found = [n for n in s.notices if n.target == c.VIEW_COMICS and n.comic_id == ident and ident is not None]
        if not found:
            raise web.HTTPNotFound()
        for notice in found:
            notice.unread = False
    elif view == c.VIEW_INBOX and action == "read":
        for notice in s.notices:
            notice.unread = False
    elif view == c.VIEW_INTERNET and action == "measure" and s.internet_enabled:
        if s.measuring or s.measure_now.is_set():
            raise web.HTTPConflict()
        s.measure_now.set()
    elif view == c.VIEW_TRAFFIC and action == "refresh":
        s.traffic_wake.set()
    elif view == c.VIEW_TAPO and action == "switch" and type(data.get("on")) is bool:
        plug = next((p for p in s.tapo.plugs if plug_id(p) == data.get("id")), None)
        if not plug or not plug.online or plug.pending_cmd or plug.is_on == data["on"]:
            raise web.HTTPConflict()
        plug.target_on = data["on"]
        plug.pending_cmd = True
        s.tapo_cmd_event.set()
    elif view == c.VIEW_SPOTIFY and action in ("play", "pause", "prev", "next", "volume", "shuffle"):
        sp = s.spotify
        if not sp.active or sp.pending_cmd:
            raise web.HTTPConflict()
        if action == "volume":
            level = data.get("level")
            if type(level) is not int or not 0 <= level <= 100:
                raise web.HTTPBadRequest()
            sp.target_vol = level
        if action == "shuffle":
            sp.target_shuffle = not sp.shuffle
        sp.pending_cmd = action
        s.spotify_cmd_event.set()
    else:
        raise web.HTTPBadRequest()
    s.generation += 1


def register(routes, state, display, path, body):
    order = (display and display.views) or c.DEFAULT_ORDER
    allowed = set(order)
    if c.VIEW_HOME in allowed:
        allowed.add(c.VIEW_CLOCK)

    def view_id(req):
        value = req.match_info["view"]
        if not value.isascii() or not value.isdigit() or len(value) > 2 or int(value) not in allowed:
            raise web.HTTPNotFound()
        return int(value)

    @routes.get("/portal")
    async def portal(req):
        return web.FileResponse(Path(__file__).with_name("portal.html"))

    @routes.get("/portal.js")
    async def script(req):
        return web.FileResponse(Path(__file__).with_name("portal.js"))

    @routes.get("/api/portal")
    async def menu(req):
        return web.json_response(dict(pages=c.app_pages(order), names=c.VIEW_NAMES, place=state.place_name,
                                      favorites=c.favorite_views(order, getattr(display, "favorites", None))))

    @routes.get("/api/portal/{view}")
    async def page(req):
        view = view_id(req)
        hours = req.query.get("hours", "24")
        if hours not in ("1", "6", "24", "168", "720"):
            raise web.HTTPBadRequest()
        with state.lock:
            watch(state, view)
            result = overview(state, view, allowed, int(hours))
        return web.json_response(result, dumps=strict_json)

    @routes.post("/api/portal/{view}")
    async def action(req):
        view = view_id(req)
        data = await body(req)
        if view==c.VIEW_BGG and data.get("action") in ("import_preview","import"):
            if req.get("display_session"):
                raise web.HTTPForbidden()
            tab=data.get("tab")
            if type(tab) is not int or tab not in (0,1):
                raise web.HTTPBadRequest()
            try:
                text,games=boardgames.prepare_import(data.get("text"),data.get("titles",False) if data["action"]=="import_preview" else False)
            except ValueError as exc:
                raise web.HTTPBadRequest(text=str(exc))
            if data["action"]=="import_preview":
                return web.json_response({"text":text,"games":[boardgames.public_game(g,{}) for g in games]})
            stamp=time.time()
            fields={"boardgames.bestsellers":text,"boardgames.imported_at":stamp} if tab else {
                "boardgames.hotness":text,"boardgames.hotness_imported_at":stamp}
            with state.lock:
                try:
                    merge(path,fields)
                except OSError:
                    raise web.HTTPServiceUnavailable()
                boardgames.apply_import(state,tab,games,stamp)
            return web.json_response({"count":len(games)})
        with state.lock:
            if view==c.VIEW_LAN and data.get("action")=="enable":
                enabled=data.get("enabled")
                if type(enabled) is not bool or not state.lan.snapshot()["available"]:
                    raise web.HTTPBadRequest()
                try:
                    merge(path,{"lan.enabled":enabled})
                    state.lan.toggle(enabled)
                except (ValueError,OSError):
                    raise web.HTTPServiceUnavailable()
                state.generation+=1
            elif view==c.VIEW_TIMELAPSE and data.get("action")=="recording":
                enabled=data.get("enabled")
                if type(enabled) is not bool or not state.timelapse.snapshot()["available"]:
                    raise web.HTTPBadRequest()
                try:
                    merge(path,{"printer_camera.timelapse_enabled":enabled})
                    state.timelapse.toggle(enabled)
                except OSError:
                    raise web.HTTPServiceUnavailable()
                if not enabled:state.timelapse_capture_until=0.
                state.generation+=1
            else:
                command(state, view, data)
        return web.json_response({})

    @routes.get("/api/portal/{view}/tmdb-logo")
    async def tmdb_logo(req):
        if view_id(req)!=c.VIEW_MEDIA:raise web.HTTPNotFound()
        return web.FileResponse(Path(__file__).with_name("assets")/"tmdb-logo.png")

    @routes.get("/api/flight-photo/{ident}")
    async def flight_photo(req):
        ident=req.match_info["ident"]
        if c.VIEW_FLIGHTS not in allowed or not re.fullmatch("[0-9a-f]{20}",ident):
            raise web.HTTPNotFound()
        with state.lock:
            photo=state.flights.photos.get(ident)
            raw=photo.raw if photo and photo.status=="ok" else b""
        if not raw:raise web.HTTPNotFound()
        return web.Response(body=raw,content_type="image/jpeg")

    @routes.get("/api/comics/{ident}")
    async def comic_image(req):
        ident=req.match_info["ident"]
        if c.VIEW_COMICS not in allowed or not re.fullmatch("[0-9a-f]{20}",ident):
            raise web.HTTPNotFound()
        pic=state.comics.get(ident)
        if pic is None:raise web.HTTPNotFound()
        return web.Response(body=pic[0],content_type=pic[1])

    @routes.get("/api/timelapse/{ident}/{kind}")
    async def timelapse_media(req):
        if c.VIEW_TIMELAPSE not in allowed:
            raise web.HTTPNotFound()
        try:
            media=state.timelapse.media(req.match_info["ident"],req.match_info["kind"])
        except (ValueError,OSError):
            raise web.HTTPNotFound()
        headers={}
        if req.query.get("download")=="1" and req.match_info["kind"]=="clip":
            headers["Content-Disposition"]=f'attachment; filename="timelapse-{req.match_info["ident"][:8]}{media.suffix}"'
        return web.FileResponse(media,headers=headers)

    @routes.get("/api/portal/{view}/ihrysko-cover")
    async def ihrysko_cover(req):
        if view_id(req)!=c.VIEW_BGG:raise web.HTTPNotFound()
        value=req.query.get("id","")
        if not re.fullmatch(r"[1-9][0-9]{0,8}",value):raise web.HTTPBadRequest()
        ident=int(value)
        with state.lock:
            pic=state.ihrysko_covers.get(ident) if ident in {g.id for g in state.ihrysko_items} else None
        if pic is None:raise web.HTTPNotFound()
        return web.Response(body=await asyncio.to_thread(jpeg,pic),content_type="image/jpeg")

    @routes.get("/api/portal/{view}/image")
    async def image(req):
        view = view_id(req)
        value = req.query.get("index", "0")
        if not value.isascii() or not value.isdigit() or len(value) > 10:
            raise web.HTTPBadRequest()
        hd = req.query.get("hd","1")
        if hd not in ("1","2","3"):
            raise web.HTTPBadRequest()
        product = req.query.get("product", "cmax")
        if product not in ("cmax", "precip"):
            raise web.HTTPBadRequest()
        if view == c.VIEW_FRAME:
            try:
                raw = await asyncio.to_thread(state.frame.jpeg, int(value))
            except (ValueError, *STORAGE_ERRORS):
                raise web.HTTPNotFound()
        else:
            raw = await asyncio.to_thread(picture, state, view, int(value), req.query.get("lightning") != "0", int(hd), product)
        return web.Response(body=raw, content_type="image/jpeg")

    detail_lock = asyncio.Lock()

    @routes.get("/api/portal/{view}/detail")
    async def detail(req):
        series, index = req.query.get("series"), req.query.get("index", "")
        period=req.query.get("period","48h")
        if view_id(req) != c.VIEW_MEDIA or series not in ("0", "1") or period not in ("48h","week") or not re.fullmatch("[0-9]{1,2}", index):
            raise web.HTTPBadRequest()
        with state.lock:
            if period=="week":
                ident=req.query.get("id","")
                if not re.fullmatch("[0-9]{1,10}",ident):raise web.HTTPBadRequest()
                group=state.weekly_titles[int(series)]
                item=next((x for x in group if x.tmdb_id==int(ident)),None)
                if item is None:raise web.HTTPNotFound()
            else:
                group = state.media[int(series)]
                if int(index) >= len(group):
                    raise web.HTTPNotFound()
                item = group[int(index)]
        if detail_lock.locked():
            raise web.HTTPConflict()
        async with detail_lock:
            try:
                key = load_config(path).media.tmdb_key
                info = await asyncio.to_thread(cinema.lookup, item, series == "1", key, int(time.time()/3600))
            except Exception:
                if period=="week":raise web.HTTPBadGateway()
                # Advertised technical chart metadata is available even when
                # external film metadata is temporarily unavailable.
                info = dict(title=item.title,year=item.detail,desc="Filmový detail je dočasne nedostupný.",
                            source="",rating="",imdb_rating="")
            result = {k: info.get(k) for k in ("title", "year", "runtime", "genres", "desc", "providers",
                                                "source", "rating", "imdb_rating", "trailer", "imdb_url")}
            if period=="48h":
                result["release"] = release_metadata(item)
            if info.get("cover"):
                result["cover"] = base64.b64encode(jpeg(info["cover"])).decode()
        return web.json_response(result, dumps=strict_json)
