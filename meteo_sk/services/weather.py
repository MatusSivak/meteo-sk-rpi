"""Open-Meteo weather forecast, air quality, SHMU place geocoding, and astronomy helpers."""

from __future__ import annotations

import datetime
import json
import math
import time
import urllib.parse
import urllib.request

from ..config import LocationConfig
from ..constants import KNOWN_PLACES
from ..state import AirData, AirHour, AppState, DaySlot, ForecastData, HourSlot

USER_AGENT = "MeteoSK-RPi/8.0"


def in_slovakia(lat: float, lon: float) -> bool:
    return 47.65 < lat < 49.66 and 16.78 < lon < 22.62


def _http_get_json(url: str, timeout: float = 12.0):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def init_location(cfg: LocationConfig, state: AppState) -> None:
    with state.lock:
        state.place_name = cfg.place or "Hamuliakovo"
        state.district_name = cfg.district or "Senec"
        if cfg.lat != 0.0 or cfg.lon != 0.0:
            if in_slovakia(cfg.lat, cfg.lon):
                state.home_lat = cfg.lat
                state.home_lon = cfg.lon
                state.located = True
            else:
                state.place_issue = "Over LAT / LON"
        else:
            key = state.place_name.strip().lower()
            if key in KNOWN_PLACES:
                state.home_lat, state.home_lon = KNOWN_PLACES[key]
                state.located = True


def resolve_place_shmu(cfg: LocationConfig, state: AppState) -> bool:
    if state.located or (cfg.lat != 0.0 or cfg.lon != 0.0):
        return state.located
    q = urllib.parse.quote(cfg.place.strip())
    url = f"https://www.shmu.sk/popups/zoznam_obci.php?q={q}"
    try:
        data = _http_get_json(url, timeout=10.0)
        if not isinstance(data, list) or not data:
            with state.lock:
                state.place_issue = "Over názov obce"
            return False
        pick = data[0] if len(data) == 1 else None
        for item in data:
            if str(item.get("text", "")).strip().lower() == cfg.place.strip().lower():
                pick = item
                break
        if pick and "|" in str(pick.get("id", "")):
            lat_s, lon_s = str(pick["id"]).split("|", 1)
            lat, lon = float(lat_s), float(lon_s)
            if in_slovakia(lat, lon):
                with state.lock:
                    state.home_lat = lat
                    state.home_lon = lon
                    state.located = True
                    state.place_issue = ""
                    state.generation += 1
                return True
        with state.lock:
            state.place_issue = "Over názov obce"
        return False
    except Exception:
        with state.lock:
            state.place_issue = "Obec bez spojenia"
        return False


def _parse_hhmm_minutes(iso_ts: str) -> tuple[str, int]:
    if not iso_ts or len(iso_ts) < 16:
        return "--:--", 0
    hhmm = iso_ts[11:16]
    try:
        h, m = int(hhmm[:2]), int(hhmm[3:5])
        return hhmm, h * 60 + m
    except Exception:
        return "--:--", 0


def refresh_forecast(state: AppState) -> bool:
    with state.lock:
        lat = state.home_lat if state.located else 48.73
        lon = state.home_lon if state.located else 19.70

    url = (
        "https://api.open-meteo.com/v1/forecast?"
        f"latitude={lat:.4f}&longitude={lon:.4f}"
        "&current=temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,"
        "weather_code,wind_speed_10m,wind_direction_10m,surface_pressure,is_day"
        "&hourly=temperature_2m,precipitation_probability,precipitation,weather_code,surface_pressure"
        "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset"
        "&timezone=auto&forecast_days=5&forecast_hours=12"
    )
    try:
        raw = _http_get_json(url, timeout=12.0)
        cur = raw.get("current") or {}
        fc = ForecastData(
            valid=True,
            updated_at=time.time(),
            temp=float(cur.get("temperature_2m", 0.0) or 0.0),
            feels_like=float(cur.get("apparent_temperature", cur.get("temperature_2m", 0.0)) or 0.0),
            humidity=max(0, min(100, int(round(float(cur.get("relative_humidity_2m", 0) or 0))))),
            wind_kmh=float(cur.get("wind_speed_10m", 0.0) or 0.0),
            wind_deg=int(round(float(cur.get("wind_direction_10m", 0) or 0))) % 360,
            pressure=int(round(float(cur.get("surface_pressure", 1013) or 1013))),
            rain_mm=float(cur.get("precipitation", 0.0) or 0.0),
            wmo=int(cur.get("weather_code", 0) or 0),
            is_day=float(cur.get("is_day", 1) or 1) >= 0.5,
        )

        # Hourly (12h)
        hr = raw.get("hourly") or {}
        h_times = hr.get("time") or []
        h_temps = hr.get("temperature_2m") or []
        h_probs = hr.get("precipitation_probability") or []
        h_rain = hr.get("precipitation") or []
        h_wmo = hr.get("weather_code") or []
        h_press = hr.get("surface_pressure") or []

        for i in range(min(12, len(h_times))):
            hh = i
            ts = str(h_times[i])
            if len(ts) >= 16:
                try:
                    hh = int(ts[11:13])
                except Exception:
                    pass
            fc.hours.append(
                HourSlot(
                    hour=hh,
                    temp=float(h_temps[i] if i < len(h_temps) and h_temps[i] is not None else 0.0),
                    rain_prob=max(0, min(100, int(round(float(h_probs[i] or 0)))) if i < len(h_probs) else 0),
                    rain_mm=float(h_rain[i] or 0.0) if i < len(h_rain) else 0.0,
                    wmo=int(h_wmo[i] or 0) if i < len(h_wmo) else 0,
                )
            )

        if len(h_press) >= 4 and h_press[0] and h_press[3]:
            delta = float(h_press[3]) - float(h_press[0])
            fc.pressure_delta = delta
            fc.pressure_trend = 1 if delta >= 0.8 else (-1 if delta <= -0.8 else 0)

        # Daily (5d) + sunrise/sunset
        dy = raw.get("daily") or {}
        d_times = dy.get("time") or []
        d_wmo = dy.get("weather_code") or []
        d_max = dy.get("temperature_2m_max") or []
        d_min = dy.get("temperature_2m_min") or []
        d_prob = dy.get("precipitation_probability_max") or []
        d_sr = dy.get("sunrise") or []
        d_ss = dy.get("sunset") or []

        if d_sr:
            fc.sunrise, fc.sunrise_min = _parse_hhmm_minutes(str(d_sr[0]))
        if d_ss:
            fc.sunset, fc.sunset_min = _parse_hhmm_minutes(str(d_ss[0]))

        for i in range(min(5, len(d_times))):
            ds = str(d_times[i])
            try:
                dt = datetime.date.fromisoformat(ds[:10])
                wday = dt.weekday()
            except Exception:
                wday = 0
            fc.days.append(
                DaySlot(
                    wday=wday,
                    date_str=ds[:10],
                    t_min=float(d_min[i] or 0.0) if i < len(d_min) else 0.0,
                    t_max=float(d_max[i] or 0.0) if i < len(d_max) else 0.0,
                    rain_prob=max(0, min(100, int(round(float(d_prob[i] or 0)))) if i < len(d_prob) else 0),
                    wmo=int(d_wmo[i] or 0) if i < len(d_wmo) else 0,
                )
            )

        with state.lock:
            state.forecast = fc
            state.net_online = True
            state.generation += 1
        return True
    except Exception as exc:
        with state.lock:
            state.forecast.error = f"Počasie: {type(exc).__name__}"
            state.generation += 1
        return False


def _parse_air_history(raw: dict, now: float) -> tuple[list[AirHour], int]:
    """Return up to seven days of past hourly samples, never forecast hours."""
    hourly = raw.get("hourly") or {}
    times = hourly.get("time") or []
    end = int(now // 3600) * 3600
    start = end - 168 * 3600

    def value(key: str, i: int) -> float | None:
        try:
            val = float(hourly[key][i])
            return val if math.isfinite(val) and val >= 0 else None
        except (KeyError, IndexError, TypeError, ValueError):
            return None

    points = {}
    for i, t in enumerate(times):
        try:
            stamp = int(t)
        except (ValueError, TypeError, OverflowError):
            continue
        if start <= stamp <= end:
            points[stamp] = AirHour(stamp, value("european_aqi", i),
                                    value("pm2_5", i), value("pm10", i))
    return sorted(points.values(), key=lambda p: p.stamp), end


def refresh_air(state: AppState) -> bool:
    with state.lock:
        lat = state.home_lat if state.located else 48.73
        lon = state.home_lon if state.located else 19.70

    url = (
        "https://air-quality-api.open-meteo.com/v1/air-quality?"
        f"latitude={lat:.4f}&longitude={lon:.4f}"
        "&current=european_aqi,pm2_5,pm10,uv_index,ozone,nitrogen_dioxide,"
        "alder_pollen,birch_pollen,grass_pollen,ragweed_pollen"
        "&hourly=european_aqi,pm2_5,pm10&past_days=7&forecast_days=1"
        "&timezone=auto&timeformat=unixtime"
    )
    try:
        raw = _http_get_json(url, timeout=12.0)
        cur = raw.get("current") or {}
        pvals = [
            float(cur.get("alder_pollen") or 0.0),
            float(cur.get("birch_pollen") or 0.0),
            float(cur.get("grass_pollen") or 0.0),
            float(cur.get("ragweed_pollen") or 0.0),
        ]
        best_p = 0.0
        best_k = 0
        for idx, val in enumerate(pvals, start=1):
            if val > best_p:
                best_p = val
                best_k = idx

        received_at = time.time()
        history, history_end = _parse_air_history(raw, received_at)
        aq = AirData(
            valid=True,
            updated_at=received_at,
            history=history,
            history_end=history_end,
            timezone=raw.get("timezone") or "Europe/Bratislava",
            aqi=max(0, min(500, int(round(float(cur.get("european_aqi") or 0))))),
            pm25=float(cur.get("pm2_5") or 0.0),
            pm10=float(cur.get("pm10") or 0.0),
            uv=float(cur.get("uv_index") or 0.0),
            o3=float(cur.get("ozone") or 0.0),
            no2=float(cur.get("nitrogen_dioxide") or 0.0),
            pollen_max=int(round(best_p)),
            pollen_kind=best_k if int(round(best_p)) > 0 else 0,
        )
        with state.lock:
            state.air = aq
            state.generation += 1
        return True
    except Exception as exc:
        with state.lock:
            state.air.error = f"Ovzdušie: {type(exc).__name__}"
            state.generation += 1
        return False


def moon_phase_info(now_ts: float | None = None) -> tuple[float, int, str]:
    """Return (phase_0_to_1, illumination_pct, slovak_label)."""
    t = now_ts if now_ts is not None else time.time()
    p = ((t - 947182440.0) / 2551442.861088) % 1.0
    illum = max(0, min(100, int(round((1.0 - math.cos(p * math.tau)) * 50.0))))
    if p < 0.04 or p >= 0.96:
        lbl = "Nov"
    elif p < 0.22:
        lbl = "Dorastá"
    elif p < 0.28:
        lbl = "1. štvrť"
    elif p < 0.46:
        lbl = "Dorastá"
    elif p < 0.54:
        lbl = "Spln"
    elif p < 0.72:
        lbl = "Ubúda"
    elif p < 0.78:
        lbl = "3. štvrť"
    else:
        lbl = "Ubúda"
    return p, illum, lbl


def astro_daylight_min(lat_deg: float, yday0: int) -> int:
    decl = 0.4090928 * math.sin(0.0172024 * (float(yday0) - 80.0))
    lat_r = math.radians(lat_deg)
    cos_h = -math.tan(lat_r) * math.tan(decl) - 0.01454 / (math.cos(lat_r) * math.cos(decl))
    cos_h = max(-1.0, min(1.0, cos_h))
    return int(round(math.acos(cos_h) * 2.0 * 720.0 / math.pi))
