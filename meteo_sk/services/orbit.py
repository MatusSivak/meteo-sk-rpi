"""Propagate TLEs locally, including eclipse and twilight checks for viewing."""

import datetime as dt
import json
import math
import time
from urllib.request import urlopen

from ..constants import VIEW_ORBIT

ISS = "https://api.wheretheiss.at/v1/satellites/25544/tles"
CELESTRAK = "https://celestrak.org/NORAD/elements/gp.php?"


def elements(ids):
    """Fetch only the requested spacecraft, independently so partial outages are harmless."""
    import ephem
    from http.client import HTTPException

    errors = (OSError, ValueError, TypeError, KeyError, IndexError, HTTPException)

    def fetch(n):
        if n == "25544":
            try:
                with urlopen(ISS, timeout=8) as r:
                    data = json.loads(r.read(4096))
                return ephem.readtle("ISS", data["line1"], data["line2"])
            except errors:
                pass
        with urlopen(CELESTRAK + "CATNR=" + n + "&FORMAT=TLE", timeout=8) as r:
            name, a, b = r.read(4096).decode().splitlines()[:3]
        if a[2:7].strip() != n or (n != "25544" and not name.startswith("STARLINK-")):
            raise ValueError
        return ephem.readtle("ISS" if n == "25544" else name.strip(), a, b)

    for number in ["25544", *sorted(ids - {"25544"})]:
        try:
            item = fetch(number)
            if abs(ephem.now() - item._epoch) <= 10:
                yield item
        except errors:
            continue


def observer(lat, lon):
    import ephem

    obs = ephem.Observer()
    obs.lat, obs.lon = str(lat), str(lon)
    obs.pressure = 0
    return obs


def visible_pass(sat, lat, lon, now):
    """First sunlit arc above 10 degrees when the sun is below -6 degrees."""
    import ephem

    obs = observer(lat, lon)
    obs.date = now
    for _ in range(90):
        try:
            rise, _, peak, height, setting, _ = obs.next_pass(sat)
        except (ValueError, RuntimeError):
            return None
        if not rise or not setting or rise > now + 7:
            break
        if math.degrees(height) >= 10:
            first = None
            highest = 0
            t = float(rise)
            while t <= setting:
                obs.date = t
                sat.compute(obs)
                if math.degrees(sat.alt) >= 10 and not sat.eclipsed and math.degrees(ephem.Sun(obs).alt) < -6:
                    if first is None:
                        first = t
                    highest = max(highest, math.degrees(sat.alt))
                elif first is not None:
                    break
                t += 10 / 86400
            if first:
                start = ephem.Date(first).datetime().replace(tzinfo=dt.timezone.utc).timestamp()
                return start, round((t - first) * 86400), round(highest)
        obs.date = setting + ephem.minute
    return None


def position(sat, lat, lon, now):
    import ephem

    if abs(now - sat._epoch) > 10:
        raise ValueError("Stale TLE")
    obs = observer(lat, lon)
    obs.date = now
    sun = ephem.Sun(obs)
    sun_lon = (math.degrees(sun.ra - obs.sidereal_time() + obs.lon) + 180) % 360 - 180
    path = []
    for seconds in range(-1200, 4801, 60):
        sat.compute(now + seconds / 86400)
        path.append((math.degrees(sat.sublong), math.degrees(sat.sublat)))
    sat.compute(obs)
    radius = 6371 + sat.elevation / 1000
    axis = (398600.44 * (86400 / (2 * math.pi * sat._n)) ** 2) ** (1 / 3)
    return dict(
        name=sat.name,
        height=round(sat.elevation / 1000),
        speed=round(math.sqrt(398600.44 * (2 / radius - 1 / axis)) * 3600),
        distance=round(sat.range / 1000),
        path=path,
        sun=(sun_lon, math.degrees(sun.dec)),
        home=(lon, lat),
        time=time.time(),
    )


def run_orbit(cfg, state):
    try:
        import ephem
    except ImportError:
        state.orbit_message = "Chýba PyEphem • spusti install.sh"
        state.bump()
        return
    targets = (
        {str(n) for n in cfg.starlink_ids[:6] if str(n).isdigit()}
        if isinstance(cfg.starlink_ids, list)
        else set()
    )
    sats, predictions = [], {}
    due = 0
    while not state.stop_event.is_set():
        state.orbit_wake.clear()
        if time.monotonic() >= due:
            fresh = list(elements(targets))
            due = time.monotonic() + (21600 if fresh else 1800)
            # Retain previously fetched elements during temporary service outages.
            by_name = {s.name: s for s in [*sats, *fresh] if abs(ephem.now() - s._epoch) <= 10}
            sats = sorted(by_name.values(), key=lambda s: (s.name != "ISS", s.name))
            predictions = {}
            with state.lock:
                selected = state.orbit_names[state.orbit_index]
                state.orbit_names = [s.name for s in sats] or ["ISS"]
                state.orbit_ready = bool(sats)
                state.orbit_index = state.orbit_names.index(selected) if selected in state.orbit_names else 0
        with state.lock:
            index, lat, lon = state.orbit_index, state.home_lat, state.home_lon
            active = state.view_id == VIEW_ORBIT and not state.launcher_open
        if active:
            try:
                sat = sats[index]
                now = ephem.now()
                result = position(sat, lat, lon, now)
                key = (index, lat, lon)
                until, event = predictions.get(key, (0, None))
                if time.time() >= until:
                    event = visible_pass(sat, lat, lon, now)
                    predictions[key] = (event[0] + event[1] if event else time.time() + 3600, event)
                result["pass"] = event
                message = ""
            except (ValueError, IndexError, RuntimeError, OverflowError):
                result, message = None, "Dráha je nedostupná alebo neaktuálna"
            with state.lock:
                if index == state.orbit_index:
                    state.orbit_data, state.orbit_message = result, message
                    state.generation += 1
        state.orbit_wake.wait(4 if active else 30)
