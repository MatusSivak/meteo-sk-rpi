"""SHMU CMAX precipitation radar, EUMETSAT satellite imagery, and MeteoAlarm CAP weather alerts."""

from __future__ import annotations

import datetime
import io
import json
import math
import re
import time
import urllib.request
import xml.etree.ElementTree as ET

from PIL import Image

from ..constants import RADAR_HISTORY, SHMU_ECHOES, SHMU_SHADES
from ..state import AlertData, AppState, RadarFrame

try:
    import numpy as np  # type: ignore
except ImportError:
    np = None

USER_AGENT = "MeteoSK-RPi/8.0"

_RADAR_RE = re.compile(r"cmax\.kruh\.(\d{4})(\d{2})(\d{2})\.(\d{2})(\d{2})\.0\.png")
_PRECIP_RE = re.compile(r"pcp\.1h\.(\d{4})(\d{2})(\d{2})\.(\d{2})(\d{2})\.0\.png")
_PRECIP_URL = "https://www.shmu.sk/data/dataradary/data.1hrain/"
# Official SHMÚ rainfall amount (mm) legend: /img/radary/data.1hrain.png.
PRECIP_COLORS = ((0,255,255),(0,221,255),(0,187,255),(0,153,255),(0,120,255),(0,85,255),
                 (0,255,0),(43,255,0),(85,255,0),(128,255,0),(170,255,0),(213,255,0),
                 (255,255,0),(255,213,0),(255,170,0),(255,128,0),(255,85,0),(255,43,0),
                 (255,0,0),(200,0,200),(255,0,255))
_SAT_RE = re.compile(r"img-147-(\d{4})(\d{2})(\d{2})-(\d{2})(\d{2})-eums-\.jpg")


def merc_y(lat: float) -> float:
    return math.asinh(math.tan(math.radians(lat))) * 57.29577951308232


def shmu_src_x(lon: float) -> float:
    return (lon - 13.6) * 800.0 / (23.79 - 13.6)


def shmu_src_y(lat: float) -> float:
    return (merc_y(50.7) - merc_y(lat)) * 550.0 / (merc_y(50.7) - merc_y(46.05))


def _http_get_bytes(url: str, timeout: float = 12.0) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Cache-Control": "no-cache",
            "Accept-Encoding": "identity",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _parse_utc_stamp(y: str, mo: str, d: str, h: str, mi: str) -> float:
    dt = datetime.datetime(int(y), int(mo), int(d), int(h), int(mi), tzinfo=datetime.timezone.utc)
    return dt.timestamp()


def _list_shmu_files(is_sky: bool, limit: int) -> list[tuple[str, float]]:
    url = (
        "https://www.shmu.sk/api/v1/meteo/getsatellitedata"
        if is_sky
        else "https://www.shmu.sk/api/v1/meteo/getradardata"
    )
    raw = _http_get_bytes(url, timeout=12.0).decode("utf-8", errors="ignore")
    pat = _SAT_RE if is_sky else _RADAR_RE
    now_ts = time.time() + 600
    seen: set[str] = set()
    items: list[tuple[str, float]] = []
    for m in pat.finditer(raw):
        fname = m.group(0)
        if fname in seen:
            continue
        seen.add(fname)
        try:
            st = _parse_utc_stamp(*m.groups())
            if st <= now_ts:
                items.append((fname, st))
        except Exception:
            continue
    items.sort(key=lambda x: x[1], reverse=True)
    return items[:limit]


def _classify_shmu_png(png_bytes: bytes) -> tuple[Image.Image, list[list[int]] | None]:
    """Decode SHMU 800x550 CMAX PNG into a clean RGBA echo overlay (transparent non-echo pixels)."""
    img = Image.open(io.BytesIO(png_bytes)).convert("RGBA")
    if np is not None:
        arr = np.asarray(img, dtype=np.int16)
        r, g, b, a = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2], arr[:, :, 3]
        gray_mask = (np.abs(r - g) < 12) & (np.abs(g - b) < 12)
        blue_bg = (r > 30) & (b > g) & (g > 80) & (b < 200)
        valid = (a >= 80) & (~gray_mask) & (~blue_bg)

        out = np.zeros((arr.shape[0], arr.shape[1], 4), dtype=np.uint8)
        if np.any(valid):
            shades = np.asarray(SHMU_SHADES[1:], dtype=np.int32)  # (15, 3)
            echo_rgb = np.asarray([c for c in SHMU_ECHOES[1:]], dtype=np.uint8)  # (15, 3)
            vr = r[valid][:, None].astype(np.int32)
            vg = g[valid][:, None].astype(np.int32)
            vb = b[valid][:, None].astype(np.int32)
            dists = (vr - shades[:, 0]) ** 2 + (vg - shades[:, 1]) ** 2 + (vb - shades[:, 2]) ** 2
            best = np.argmin(dists, axis=1)
            out_valid = np.empty((best.shape[0], 4), dtype=np.uint8)
            out_valid[:, :3] = echo_rgb[best]
            out_valid[:, 3] = 225
            out[valid] = out_valid
        return Image.fromarray(out, mode="RGBA"), None

    # Fallback without numpy (slower, downsampled 2x for speed on RPi without numpy)
    small = img.resize((400, 275), Image.Resampling.NEAREST)
    px = small.load()
    out_img = Image.new("RGBA", small.size, (0, 0, 0, 0))
    opx = out_img.load()
    for y in range(small.height):
        for x in range(small.width):
            r, g, b, a = px[x, y]
            if a < 80 or (abs(r - g) < 12 and abs(g - b) < 12) or (r > 30 and b > g > 80 and b < 200):
                continue
            best_i = 1
            best_d = 999999
            for i in range(1, 16):
                sr, sg, sb = SHMU_SHADES[i]
                d = (r - sr) ** 2 + (g - sg) ** 2 + (b - sb) ** 2
                if d < best_d:
                    best_d = d
                    best_i = i
            er, eg, eb = SHMU_ECHOES[best_i]
            opx[x, y] = (er, eg, eb, 225)
    return out_img.resize((800, 550), Image.Resampling.NEAREST), None


def _check_rain_near(raw_rgba: Image.Image, lat: float, lon: float) -> bool:
    """Check if precipitation echo exists within ~25 km of home location on 800x550 SHMU image."""
    cx = int(round(shmu_src_x(lon)))
    cy = int(round(shmu_src_y(lat)))
    # ~25 km is roughly 28 px on 800x550 SHMU CMAX map
    x0, x1 = max(0, cx - 28), min(raw_rgba.width, cx + 29)
    y0, y1 = max(0, cy - 28), min(raw_rgba.height, cy + 29)
    if x1 <= x0 or y1 <= y0:
        return False
    crop = raw_rgba.crop((x0, y0, x1, y1))
    alpha = crop.getchannel("A")
    # Consider nearby rain if at least 12 echo pixels are detected
    nonzero = sum(1 for v in alpha.getdata() if v > 100)
    return nonzero >= 12


def _fetch_radar_frame(fname: str, stamp: float) -> RadarFrame:
    url = f"https://www.shmu.sk/data/dataradary/data.cmax/{fname}"
    data = _http_get_bytes(url, timeout=12.0)
    rgba, _ = _classify_shmu_png(data)
    return RadarFrame(stamp=stamp, filename=fname, raw_png=rgba)


def refresh_radar(state: AppState) -> bool:
    with state.lock:
        existing = {f.stamp: f for f in state.radar.frames}
        located = state.located
        home_lat, home_lon = state.home_lat, state.home_lon

    candidates: list[tuple[str, float]] = []
    try:
        candidates = _list_shmu_files(is_sky=False, limit=RADAR_HISTORY)
    except Exception:
        candidates = []

    now_ts = time.time()
    list_stale = bool(candidates) and (now_ts - candidates[0][1] > 720)
    if not candidates or list_stale:
        # Fallback: probe latest 5-minute UTC timestamps directly
        base = int(now_ts // 300 - 1) * 300
        probe: list[tuple[str, float]] = []
        for i in range(RADAR_HISTORY + 2):
            ts = float(base - i * 300)
            dt = datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc)
            probe.append((dt.strftime("cmax.kruh.%Y%m%d.%H%M.0.png"), ts))
        candidates = probe

    fetched: list[RadarFrame] = []
    last_err = ""
    with state.lock:
        state.radar.loading_history = True
        state.generation += 1

    for fname, stamp in candidates:
        if len(fetched) >= RADAR_HISTORY:
            break
        if stamp in existing:
            fetched.append(existing[stamp])
            continue
        try:
            frame = _fetch_radar_frame(fname, stamp)
            fetched.append(frame)
            # Publish newest frame immediately so UI shows data fast
            if len(fetched) == 1:
                rain_near = _check_rain_near(frame.raw_png, home_lat, home_lon) if (located and frame.raw_png) else False
                with state.lock:
                    merged = [frame] + [f for f in state.radar.frames if f.stamp != frame.stamp]
                    merged.sort(key=lambda f: f.stamp, reverse=True)
                    state.radar.frames = merged[:RADAR_HISTORY]
                    state.lightning_wake.set()
                    state.radar.rain_near = rain_near
                    state.radar.error = ""
                    state.generation += 1
        except Exception as exc:
            last_err = f"Radar: {type(exc).__name__}"
            if fetched:
                continue

    if fetched:
        fetched.sort(key=lambda f: f.stamp, reverse=True)
        newest = fetched[0]
        rain_near = _check_rain_near(newest.raw_png, home_lat, home_lon) if (located and newest.raw_png) else False
        with state.lock:
            state.radar.frames = fetched[:RADAR_HISTORY]
            state.lightning_wake.set()
            state.radar.rain_near = rain_near
            state.radar.loading_history = False
            state.radar.error = ""
            state.radar.history_error = "" if len(fetched) > 1 else last_err
            state.generation += 1
        return True

    with state.lock:
        state.radar.loading_history = False
        state.radar.error = last_err or "Radar nedostupný"
        state.generation += 1
    return False


def list_precip_frames(raw: bytes, now: float) -> list[tuple[str, float]]:
    """Only listed, real rolling 1h precipitation products, in UTC."""
    results = {}
    payload = json.loads(raw)
    for product in payload if isinstance(payload, list) else ():
        if not isinstance(product, dict) or product.get("product") != "data.1hrain":
            continue
        for item in product.get("items", ()):
            if not isinstance(item, dict):
                continue
            name = item.get("fname", "")
            match = _PRECIP_RE.fullmatch(name) if isinstance(name, str) else None
            if not match:
                continue
            try:
                stamp = _parse_utc_stamp(*match.groups())
            except ValueError:
                continue
            if now - 86400 <= stamp <= now + 60:
                results[stamp] = name
    return [(results[t], t) for t in sorted(results, reverse=True)[:RADAR_HISTORY]]


def decode_precip(png: bytes) -> Image.Image:
    """Keep the original mm palette and coverage masks; no conversion from dBZ."""
    with Image.open(io.BytesIO(png)) as image:
        if image.format != "PNG" or image.size != (800, 550):
            raise ValueError("Unexpected precipitation raster")
        rgba = image.convert("RGBA")
    if np is not None:
        arr = np.array(rgba)
        rgb = arr[:, :, :3].astype(np.int16)
        # Source gray is outside coverage, and semi-transparent black is a map
        # border, not rainfall. Fade gray no-data coverage without recoloring rain.
        gray = (rgb.max(axis=2) - rgb.min(axis=2)) < 12
        covered_gray = gray & (rgb.max(axis=2) > 180) & (arr[:,:,3] >= 128)
        arr[gray,3] = 0
        arr[covered_gray] = (120,130,148,65)
        return Image.fromarray(arr, mode="RGBA")
    px = rgba.load()
    for y in range(rgba.height):
        for x in range(rgba.width):
            r,g,b,a = px[x,y]
            if max(r,g,b) - min(r,g,b) < 12:
                px[x,y] = (120,130,148,65) if max(r,g,b)>180 and a>=128 else (0,0,0,0)
    return rgba


def refresh_precip(state: AppState) -> bool:
    """Retain the last genuine frames on failure and never advertise fallback timestamps."""
    with state.lock:
        existing = {f.stamp:f for f in state.radar.precip_frames}
    results = {}
    try:
        raw = _http_get_bytes("https://www.shmu.sk/api/v1/meteo/getradardata")
        listed = list_precip_frames(raw, time.time())
        for name, stamp in listed:
            if stamp in existing:
                results[stamp] = existing[stamp]
                continue
            if state.stop_event.is_set():
                break
            try:
                frame = RadarFrame(stamp=stamp, filename=name,
                                   raw_png=decode_precip(_http_get_bytes(_PRECIP_URL + name)))
            except Exception:
                continue
            results[stamp] = frame
            # Make the first available frame visible immediately.
            with state.lock:
                merged = {**existing, **results}
                state.radar.precip_frames = [merged[t] for t in sorted(merged, reverse=True)[:RADAR_HISTORY]]
                state.radar.precip_error = ""
                state.generation += 1
        error = "" if results and listed and listed[0][1] in results else "Úhrn zrážok: najnovšia snímka nedostupná"
    except Exception:
        error = "Úhrn zrážok: zdroj nedostupný"
    with state.lock:
        merged = {**existing, **results}
        state.radar.precip_frames = [merged[t] for t in sorted(merged, reverse=True)[:RADAR_HISTORY]]
        state.radar.precip_error = error
        state.generation += 1
    return bool(results) and not error


def run_precip(state: AppState) -> None:
    while not state.stop_event.is_set():
        ok = refresh_precip(state)
        if state.stop_event.wait(180 if ok else 60):
            return


def refresh_satellite(state: AppState) -> bool:
    try:
        items = _list_shmu_files(is_sky=True, limit=2)
    except Exception:
        items = []

    if not items:
        base = int(time.time() // 600 - 4) * 600
        for i in range(3):
            ts = float(base - i * 600)
            dt = datetime.datetime.fromtimestamp(ts, tz=datetime.timezone.utc)
            items.append((dt.strftime("img-147-%Y%m%d-%H%M-eums-.jpg"), ts))

    last_err = ""
    for fname, stamp in items:
        with state.lock:
            if state.radar.satellite_at == stamp and state.radar.satellite_img is not None:
                return True
        try:
            url = f"https://www.shmu.sk/data/datadruzice/147/{fname}"
            raw = _http_get_bytes(url, timeout=12.0)
            img = Image.open(io.BytesIO(raw)).convert("RGB")
            with state.lock:
                state.radar.satellite_img = img
                state.radar.satellite_at = stamp
                state.radar.satellite_error = ""
                state.generation += 1
            return True
        except Exception as exc:
            last_err = f"Družica: {type(exc).__name__}"

    with state.lock:
        state.radar.satellite_error = last_err or "Družica nedostupná"
        state.generation += 1
    return False


def _translate_alert_event(raw: str) -> str:
    s = raw.lower()
    if "thunder" in s or "búrk" in s or "burk" in s:
        return "Búrky"
    if "wind" in s or "vietor" in s:
        return "Silný vietor"
    if "ice" in s or "poľadov" in s or "poladov" in s or "glaze" in s:
        return "Poľadovica"
    if "snow" in s or "sneh" in s:
        return "Sneženie"
    if "rain" in s or "dážď" in s or "dazd" in s:
        return "Silný dážď"
    if "fog" in s or "hml" in s:
        return "Hustá hmla"
    if "high-temp" in s or "heat" in s or "vysok" in s:
        return "Horúčavy"
    if "low-temp" in s or "cold" in s or "nízk" in s or "nizk" in s or "mráz" in s or "mraz" in s:
        return "Silný mráz"
    if "flood" in s or "povod" in s:
        return "Povodeň"
    return "Výstraha"


def refresh_alerts(state: AppState) -> bool:
    with state.lock:
        district = (state.district_name or "Senec").strip().lower()

    url = "https://feeds.meteoalarm.org/feeds/meteoalarm-legacy-atom-slovakia"
    try:
        xml_bytes = _http_get_bytes(url, timeout=12.0)
        root = ET.fromstring(xml_bytes)
        ns = {
            "atom": "http://www.w3.org/2005/Atom",
            "cap": "urn:oasis:names:tc:emergency:cap:1.2",
        }
        now_utc = datetime.datetime.now(datetime.timezone.utc)
        best = AlertData(valid=True, updated_at=time.time())

        for entry in root.findall("atom:entry", ns):
            title = (entry.findtext("atom:title", "", ns) or "").strip()
            area = (entry.findtext("cap:areaDesc", "", ns) or "").strip()
            severity = (entry.findtext("cap:severity", "", ns) or "").strip()
            event = (entry.findtext("cap:event", "", ns) or "").strip()
            expires = (entry.findtext("cap:expires", "", ns) or "").strip()

            area_l = area.lower()
            title_l = title.lower()
            match = (district in area_l) or (district in title_l)
            if not match and district in ("senec", "pezinok", "malacky"):
                match = ("bratislav" in area_l) or ("sk010" in area_l)
            if not match and ("slovak" not in area_l and "slovensk" not in area_l):
                continue

            exp_dt = None
            if expires:
                try:
                    exp_dt = datetime.datetime.fromisoformat(expires.replace("Z", "+00:00"))
                    if exp_dt.tzinfo is None:
                        exp_dt = exp_dt.replace(tzinfo=datetime.timezone.utc)
                    if exp_dt < now_utc:
                        continue
                except Exception:
                    pass

            sev_l = f"{severity} {event} {title}".lower()
            lvl = 0
            if "extreme" in sev_l or "red" in sev_l:
                lvl = 3
            elif "severe" in sev_l or "orange" in sev_l:
                lvl = 2
            elif "moderate" in sev_l or "yellow" in sev_l:
                lvl = 1

            if lvl > 0 and lvl >= best.level:
                best.level = lvl
                best.event = _translate_alert_event(event or title)
                if exp_dt is not None:
                    local_exp = exp_dt.astimezone()
                    best.until = local_exp.strftime("do %H:%M")
                else:
                    best.until = ""

        with state.lock:
            state.alert = best
            state.generation += 1
        return True
    except Exception:
        return False
