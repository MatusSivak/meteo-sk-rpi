"""Live ADS-B Flight Radar service (adsb.fi + adsb.lol fallback) and adsbdb.com route lookup."""

from __future__ import annotations

import json
import math
import re
import time
import urllib.request

from ..constants import FLIGHT_RANGES_KM, FLIGHT_RANGES_NM, MAX_FLIGHTS
from ..state import AppState, Flight, RouteInfo
from .flight_photos import registration

USER_AGENT = "MeteoSK-RPi/8.0"
TRACK_WINDOW = 300.0
PREDICT_SECONDS = 120.0
MAX_POSITION_AGE = 30.0
MAX_TRACK_GAP = 60.0
MAX_TRACKS = 128
MAX_TRACK_POINTS = 64


def _http_get_json(url: str, timeout: float = 10.0):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


def _flight_sort_key(f: Flight):
    return (0 if f.emergency else 1, 1 if f.on_ground else 0, f.dist_km)


def _parse_aircraft(raw: dict, lat0: float, lon0: float, max_km: float, now: float | None = None) -> tuple[list[Flight], int]:
    now = time.monotonic() if now is None else now
    ac_list = raw.get("aircraft") or raw.get("ac") or []
    cos_lat = math.cos(math.radians(lat0))
    out: list[Flight] = []
    seen = 0

    for item in ac_list:
        if not isinstance(item, dict):
            continue
        lat = item.get("lat")
        lon = item.get("lon")
        if lat is None or lon is None:
            continue
        try:
            lat_f, lon_f = float(lat), float(lon)
        except Exception:
            continue
        if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lon_f <= 180.0):
            continue

        dn = (lat_f - lat0) * 111.132
        de = (lon_f - lon0) * 111.320 * cos_lat
        dist_km = math.hypot(dn, de)
        if dist_km > max_km * 1.15:
            continue

        callsign = str(item.get("flight") or "").strip().upper()
        callsign = callsign if re.fullmatch(r"[A-Z0-9]{3,8}", callsign) else ""
        call = str(callsign or item.get("r") or item.get("hex") or "LET").strip().upper()[:8]
        atype = str(item.get("t") or "").strip().upper()[:4]

        on_ground = False
        alt_m = 0
        alt_baro = item.get("alt_baro")
        alt_geom = item.get("alt_geom")
        if isinstance(alt_baro, str) and alt_baro.lower().startswith("ground"):
            on_ground = True
        else:
            raw_alt = alt_baro if isinstance(alt_baro, (int, float)) else alt_geom
            if isinstance(raw_alt, (int, float)):
                m = int(round(float(raw_alt) * 0.3048))
                if m <= 30:
                    on_ground = True
                else:
                    alt_m = max(0, min(25000, m))

        gs = item.get("gs")
        speed_kmh = max(0, min(2500, int(round(float(gs) * 1.852)))) if isinstance(gs, (int, float)) and gs > 0 else 0
        if not on_ground and alt_m == 0 and speed_kmh < 65:
            on_ground = True

        # True-north track is direction of motion. A genuine 0° is north;
        # absent/invalid data is unknown, never silently replaced with 0°.
        heading, heading_source = None, ""
        for key in ("track", "true_heading"):
            value = item.get(key)
            if type(value) in (int, float) and math.isfinite(value) and 0 <= value <= 360:
                heading, heading_source = int(round(value)) % 360, key
                break

        vr = item.get("baro_rate") if item.get("baro_rate") is not None else item.get("geom_rate")
        vrate_ms = float(vr) * 0.00508 if isinstance(vr, (int, float)) else 0.0

        sq_raw = str(item.get("squawk") or "").strip()
        squawk = int(sq_raw) if sq_raw.isdigit() else 0
        emergency = squawk in (7500, 7600, 7700)

        seen += 1
        # ICAO address identifies the airframe even if its callsign changes.
        # Non-ICAO/anonymous or missing IDs cannot safely link observations.
        icao = str(item.get("hex") or "").strip().lower()
        icao = icao if re.fullmatch(r"[a-f0-9]{6}", icao) else ""
        age = item.get("seen_pos")
        age_known = type(age) in (int, float) and math.isfinite(age) and age >= 0
        stamp = now - age if age_known else now
        out.append(
            Flight(
                call=call,
                aircraft_type=atype,
                lat=lat_f,
                lon=lon_f,
                alt_m=alt_m,
                speed_kmh=speed_kmh,
                heading=heading,
                vrate_ms=vrate_ms,
                dist_km=dist_km,
                squawk=squawk,
                on_ground=on_ground,
                emergency=emergency,
                route_callsign=callsign,
                heading_source=heading_source,
                icao=icao, position_at=stamp, position_age_known=age_known, registration=registration(item.get("r")),
            )
        )

    out.sort(key=_flight_sort_key)
    return out[:MAX_FLIGHTS], seen


def refresh_flights(state: AppState) -> bool:
    with state.lock:
        lat0 = state.home_lat if state.located else 48.1486
        lon0 = state.home_lon if state.located else 17.1077
        r_idx = state.flights.range_idx % 3

    nm = FLIGHT_RANGES_NM[r_idx]
    max_km = float(FLIGHT_RANGES_KM[r_idx])
    urls = [
        f"https://opendata.adsb.fi/api/v3/lat/{lat0:.4f}/lon/{lon0:.4f}/dist/{nm}",
        f"https://api.adsb.lol/v2/point/{lat0:.4f}/{lon0:.4f}/{nm}",
    ]
    last_err = ""
    for url in urls:
        try:
            raw = _http_get_json(url, timeout=10.0)
            now = time.monotonic()
            aircraft, total_seen = _parse_aircraft(raw, lat0, lon0, max_km, now)
            with state.lock:
                remember_tracks(state, aircraft, now)
                state.flights.valid = True
                state.flights.updated_at = now
                state.flights.total_seen = total_seen
                state.flights.aircraft = aircraft
                state.flights.error = ""
                state.generation += 1
            return True
        except Exception as exc:
            last_err = f"ADS-B: {type(exc).__name__}"

    with state.lock:
        state.flights.error = last_err or "ADS-B nedostupné"
        state.generation += 1
    return False


def remember_tracks(state: AppState, aircraft: list[Flight], now: float) -> None:
    """Store real samples only; caller holds state.lock. No backfill or route guess."""
    tracks = state.flights.tracks
    for key in list(tracks):
        tracks[key] = [p for p in tracks[key] if 0 <= now-p[0] <= TRACK_WINDOW]
        if not tracks[key]:
            del tracks[key]
    # One sample per address per poll, favor newest reported position.
    by_id = {}
    for plane in aircraft:
        if not plane.icao or plane.position_at is None:
            continue
        if plane.icao not in by_id or plane.position_at > by_id[plane.icao].position_at:
            by_id[plane.icao] = plane
    for key, plane in by_id.items():
        if plane.on_ground:
            tracks.pop(key, None)
            continue
        stamp = plane.position_at
        if not 0 <= now-stamp <= MAX_POSITION_AGE:
            continue
        p = (stamp, plane.lat, plane.lon)
        old = tracks.get(key, [])
        if old:
            prev = old[-1]
            dt = stamp-prev[0]
            if dt <= 0:
                continue
            offset = airport_offset_km(prev[1], prev[2], (plane.lat, plane.lon))
            # Discontinuous reception or impossible position jump: restart here,
            # do not paint a connecting segment across the gap.
            if dt > MAX_TRACK_GAP or offset is None or math.hypot(*offset) > 2.0 + dt*2500.0/3600.0:
                old = []
            elif prev[1:] == p[1:]:
                # Duplicate location refreshes observation age, not geometry.
                old[-1] = p
                continue
        tracks[key] = (old + [p])[-MAX_TRACK_POINTS:]
    if len(tracks) > MAX_TRACKS:
        for key in sorted(tracks, key=lambda k: tracks[k][-1][0])[:len(tracks)-MAX_TRACKS]:
            del tracks[key]


def observed_track(state: AppState, plane: Flight, now: float) -> list[tuple[float, float]]:
    """Only samples in the preceding 5 min, ending at the reported aircraft."""
    if plane.on_ground or not plane.icao or plane.position_at is None:
        return []
    track = state.flights.tracks.get(plane.icao, [])
    # No line into a stale/out-of-order current report or a new/discontinuous point.
    if not track or track[-1][1:] != (plane.lat, plane.lon):
        return []
    return [(lat, lon) for stamp, lat, lon in track if 0 <= now-stamp <= TRACK_WINDOW]


def prediction(plane: Flight, now: float) -> tuple[float, float] | None:
    """Two-minute linear estimate (east/north km) from fresh actual ground track."""
    if (plane.on_ground or plane.heading is None or plane.heading_source != "track"
            or plane.speed_kmh <= 0 or not plane.position_age_known or plane.position_at is None
            or not 0 <= now-plane.position_at <= MAX_POSITION_AGE):
        return None
    radians = math.radians(plane.heading)
    distance = plane.speed_kmh * PREDICT_SECONDS / 3600.0
    return distance*math.sin(radians), distance*math.cos(radians)


def get_cached_route(state: AppState, call: str) -> RouteInfo | None:
    if not call:
        return None
    entry = state.flights.route_cache.get(call)
    if entry is None:
        return None
    ttl = 1800.0 if entry.found else 300.0
    if (time.monotonic() - entry.fetched_at) < ttl:
        return entry
    return None


def airport_coords(airport: dict) -> tuple[float, float] | None:
    """Only coordinates actually supplied by ADSBDB, never a guessed airport."""
    try:
        lat, lon = airport["latitude"], airport["longitude"]
        if type(lat) not in (int, float) or type(lon) not in (int, float):
            return None
        if not (math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180):
            return None
        return float(lat), float(lon)
    except (TypeError, KeyError):
        return None


def airport_offset_km(lat: float, lon: float, coords: tuple[float, float] | None) -> tuple[float, float] | None:
    """East/north direction and distance along a schematic great-circle leg."""
    if coords is None:
        return None
    a, b = math.radians(lat), math.radians(coords[0])
    dl = math.radians(coords[1] - lon)
    e = math.sin(dl) * math.cos(b)
    n = math.cos(a) * math.sin(b) - math.sin(a) * math.cos(b) * math.cos(dl)
    u = math.sin(a) * math.sin(b) + math.cos(a) * math.cos(b) * math.cos(dl)
    norm = math.hypot(e, n)
    if norm < 1e-12:
        # Antipodal endpoint has no unique great-circle bearing.
        return (0.0, 0.0) if u > 0 else None
    dist = 6371.0088 * math.atan2(norm, u)
    return (dist * e / norm, dist * n / norm)


def route_legs(plane: Flight, route: RouteInfo | None) -> dict[str, tuple[float, float] | None]:
    """Offsets from the current aircraft, not a reconstruction of actual track."""
    if plane.on_ground or route is None or not route.found or route.via_airport:
        return {"origin_leg": None, "dest_leg": None}
    return {
        "origin_leg": airport_offset_km(plane.lat, plane.lon, route.origin_coords),
        "dest_leg": airport_offset_km(plane.lat, plane.lon, route.dest_coords),
    }


def next_route_request(state: AppState) -> str:
    """Prioritize a selected plane, then progressively fetch other visible flights."""
    with state.lock:
        fl = state.flights
        # This is an in-memory lookup cache; prune expired entries to stay bounded.
        for call in list(fl.route_cache):
            if get_cached_route(state, call) is None:
                del fl.route_cache[call]
        available = [p.route_callsign for p in fl.aircraft if p.route_callsign and not p.on_ground]
        priority = [fl.route_req_call]
        fl.route_req_call = ""
        if 0 <= fl.focus_idx < len(fl.aircraft):
            priority.append(fl.aircraft[fl.focus_idx].route_callsign)
        for call in priority + available:
            if call in available and get_cached_route(state, call) is None:
                return call
    return ""


def fetch_flight_route(state: AppState, call: str) -> bool:
    call = (call or "").strip().upper()
    if len(call) < 3 or not call.isalnum():
        with state.lock:
            state.flights.route_cache[call] = RouteInfo(call=call, found=False, fetched_at=time.monotonic())
        return False

    url = f"https://api.adsbdb.com/v0/callsign/{call}"
    try:
        raw = _http_get_json(url, timeout=8.0)
        fr = (raw.get("response") or {}).get("flightroute") or {}
        orig_o = fr.get("origin") or {}
        dest_o = fr.get("destination") or {}
        air_o = fr.get("airline") or {}
        orig = str(orig_o.get("iata_code") or orig_o.get("icao_code") or "").upper()[:4]
        dest = str(dest_o.get("iata_code") or dest_o.get("icao_code") or "").upper()[:4]
        airline = str(air_o.get("name") or "")[:18]
        found = bool(orig and dest)
        info = RouteInfo(call=call, origin=orig, dest=dest, airline=airline, found=found,
                         fetched_at=time.monotonic(), origin_coords=airport_coords(orig_o),
                         dest_coords=airport_coords(dest_o), via_airport=bool(fr.get("midpoint")))
        with state.lock:
            state.flights.route_cache[call] = info
            state.generation += 1
        return found
    except Exception:
        with state.lock:
            state.flights.route_cache[call] = RouteInfo(call=call, found=False, fetched_at=time.monotonic())
            state.generation += 1
        return False
