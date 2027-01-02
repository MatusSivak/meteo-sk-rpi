"""Shared, read-only presentation rules for the Pi and phone portal."""
from __future__ import annotations

import datetime as dt
import time
from . import constants as c
from .services.commute import LOCAL


def freshness(stamp, now, limit, error=False):
    """Distinguish unavailable, stale and fresh records; never infer a measurement."""
    if not stamp or stamp > now + 60:
        return {"text": "Bez dát", "tone": "muted"}
    age = max(0, now - stamp)
    if error or age > limit:
        return {"text": "Staršie dáta", "tone": "warning"}
    return {"text": "< 1 min" if age < 60 else f"{int(age // 60)} min", "tone": "good"}


def camera_freshness(s, cam, mono=None):
    if cam.frame_img is None:
        return {"text": "Čakám na snímku", "tone": "muted"}
    if s.demo:
        return {"text": "Ukážka", "tone": "muted"}
    mono = time.monotonic() if mono is None else mono
    if not cam.last_frame_ts or mono - cam.last_frame_ts >= 10:
        return {"text": "STARŠIA SNÍMKA", "tone": "warning"}
    return {"text": "Naživo", "tone": "good"}


def view_freshness(s, view, now=None):
    now = time.time() if now is None else now
    if view in (c.VIEW_HOME, c.VIEW_CLOCK, c.VIEW_WEATHER, c.VIEW_HOURLY, c.VIEW_DAILY):
        f = s.forecast
        return freshness(f.updated_at if f.valid else 0, now, 3600, f.error)
    if view == c.VIEW_AIR:
        a = s.air
        return freshness(a.updated_at if a.valid else 0, now, 7200, a.error)
    if view in (c.VIEW_RADAR_LOCAL, c.VIEW_RADAR_SK):
        f = s.radar.frames
        return freshness(f[0].stamp if f and (view != c.VIEW_RADAR_LOCAL or s.located) else 0, now, 1200, s.radar.error)
    if view == c.VIEW_SATELLITE:
        return freshness(s.radar.satellite_at, now, 3600, s.radar.satellite_error)
    if view == c.VIEW_INTERNET:
        return freshness(s.net_stats.get("at", 0), now, 180)
    if view == c.VIEW_CALENDAR:
        return freshness(s.calendar.updated_at if s.calendar.valid else 0, now, 3600, s.calendar.error)
    if view == c.VIEW_FLIGHTS:
        return freshness(s.flights.updated_at if s.flights.valid else 0, time.monotonic(), 60, s.flights.error)
    if view == c.VIEW_PRINTER_CAM or view == c.VIEW_CAMERA:
        return camera_freshness(s, s.camera if view == c.VIEW_CAMERA else s.printer_camera)
    if view == c.VIEW_TRAFFIC:
        stamps = [t.at for t in s.routes.values() if t.at is not None]
        return freshness(max(stamps, default=0), now, 1800, s.routes_error)
    if view == c.VIEW_TV:
        return freshness(s.tv_at,now,12*3600,s.tv_error)
    if view == c.VIEW_MEDIA:
        return freshness(s.media_updated, now, 7200)
    if view == c.VIEW_RELEASES:
        return freshness(s.release_times[s.release_tab], now, 86400, s.release_errors[s.release_tab])
    return None


def home_priorities(s, enabled, now=None):
    """Current conditions only; use the inbox for historical notifications."""
    now = time.time() if now is None else now
    if not s.dynamic_home:
        return []
    cards = []
    def add(target, title, detail, tone):
        if target in enabled:
            cards.append(dict(target=target, title=title, detail=detail, tone=tone))
    a = s.alert
    if a.valid and a.level and 0 <= now - a.updated_at < 7200:
        add(c.VIEW_WEATHER, f"Výstraha {a.level}. stupňa", f"{a.event} {a.until}".strip(), "danger" if a.level >= 2 else "warning")
    n = s.net_stats
    if n.get("online") is False and freshness(n.get("at", 0), now, 180)["tone"] == "good":
        add(c.VIEW_INTERNET, "Výpadok internetu", n.get("status", "Spojenie nedostupné"), "danger")
    air = s.air
    if air.valid and air.aqi > 60 and view_freshness(s, c.VIEW_AIR, now)["tone"] == "good":
        add(c.VIEW_AIR, "Zhoršené ovzdušie", f"EAQI {air.aqi} · {c.aqi_info_sk(air.aqi)[0]}", "danger" if air.aqi > 80 else "warning")
    if s.located and s.radar.rain_near and view_freshness(s, c.VIEW_RADAR_LOCAL, now)["tone"] == "good":
        add(c.VIEW_RADAR_LOCAL, "Zrážky v okolí", "Aktuálny radar SHMÚ", "warning")
    elif s.forecast.valid and view_freshness(s, c.VIEW_WEATHER, now)["tone"] == "good":
        # Forecast contains local hour-of-day, not full dates. Match the next two
        # hours against the bounded (12-hour) forecast, including midnight.
        hour = dt.datetime.fromtimestamp(now, LOCAL).hour
        for offset in (0, 1, 2):
            h = next((h for h in s.forecast.hours if h.hour == (hour + offset) % 24), None)
            if h and h.rain_prob >= 60 and h.rain_mm >= .1:
                add(c.VIEW_HOURLY if c.VIEW_HOURLY in enabled else c.VIEW_WEATHER,
                    "Pravdepodobné zrážky", f"{h.hour:02d}:00 · {h.rain_prob} % · Predpoveď", "warning")
                break
    if c.VIEW_LAN in enabled:
        lan=s.lan.summary()
        if lan["enabled"] and lan["at"] and now-lan["at"]<690 and lan["new"]:
            add(c.VIEW_LAN, "Nové zariadenia v sieti", f"{lan['new']} neoznačených zariadení", "info")
    p = s.printer_status
    if p.online and p.state in ("error", "paused", "complete") and freshness(p.updated_at, now, 120)["tone"] == "good":
        add(c.VIEW_PRINTER_CAM, {"error":"Chyba tlače","paused":"Tlač pozastavená","complete":"Tlač dokončená"}[p.state],
            p.filename or p.model, "danger" if p.state == "error" else "warning" if p.state == "paused" else "good")
    for notice in s.notices:
        if notice.unread and 0 <= now - notice.at < 86400:
            # Previously resolved outages/alerts remain in the inbox, not as live warnings.
            add(c.VIEW_INBOX, "Nový oznam", notice.title, "info")
            break
    severity = {"danger": 0, "warning": 1, "good": 2, "info": 3}
    return sorted(cards, key=lambda x: severity[x["tone"]])
