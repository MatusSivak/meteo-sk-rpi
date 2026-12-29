"""Public Slovak road reports, travel times and CINEMAX release lists."""

from dataclasses import dataclass
import datetime
import html
from http.client import HTTPException
import json
import re
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import urlopen


@dataclass(frozen=True)
class Card:
    title: str
    body: str
    tag: str = ""
    link: str = ""


def plain(value):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", value)).split())


def fetch(url, limit=1_500_000):
    with urlopen(url, timeout=8) as response:
        raw = response.read(limit + 1)
        if len(raw) > limit or response.geturl().split("/")[2] != url.split("/")[2]:
            raise ValueError
        return raw.decode("utf-8")


CINEMA = "https://www.cine-max.sk/filmy/"
ERRORS = (ValueError, TypeError, KeyError, IndexError, AttributeError, OSError, HTTPException, OverflowError)


def films(source, upcoming):
    rows = {}
    for part in re.split(r'<div\s+class=["\x27]film-box["\x27]>', source)[1:]:

        def get(pattern):
            match = re.search(pattern, part, re.S)
            return plain(match[1]) if match else ""

        slug = get(r'/filmy/film/([a-z0-9-]+)["\x27]')
        title = get(r"<h4>(.*?)</h4>")
        if not title or not slug or len(slug) > 180:
            continue
        info = [get(r"<p>(.*?)</p>"), get(r"(\d+ min)"), get(r'badge vek["\x27]>(\d+)')]
        if info[-1]:
            info[-1] += "+"
        date = get(r"Premiéra:\s*(\d{1,2}\.\d{1,2}\.\d{4})")
        if upcoming:
            if not date:
                continue
            try:
                date = datetime.datetime.strptime(date, "%d.%m.%Y").date().isoformat()
            except ValueError:
                continue
        rows[slug] = Card(
            title, "  •  ".join(s for s in info if s), date if upcoming else "", CINEMA + "film/" + slug
        )
    if not rows:
        raise ValueError("Empty cinema listing")
    return sorted(rows.values(), key=lambda row: row.tag)


def run_releases(state):
    while not state.stop_event.is_set():
        state.releases_wake.clear()
        for tab, section in enumerate(("pripravujeme", "hrame")):
            if state.stop_event.is_set():
                return
            try:
                data = films(fetch(CINEMA + section), tab == 0)
            except ERRORS:
                data = None
            with state.lock:
                if data:
                    state.releases[tab] = data
                    state.release_times[tab] = time.time()
                state.release_errors[tab] = "" if data else "Obnova zlyhala"
                state.generation += 1
        state.releases_wake.wait(21600 if not any(state.release_errors) else 1800)


ROAD_URL = "https://www.zjazdnost.sk/map/view.html"
PLACES = {
    "Hamuliakovo": "48.0439,17.2533",
    "Šamorín": "48.0269,17.3127",
    "Rovinka": "48.0978,17.2372",
    "Bratislava": "48.1486,17.1077",
}
LEGS = (
    ("Hamuliakovo", "Bratislava"),
    ("Šamorín", "Bratislava"),
    ("Rovinka", "Bratislava"),
    ("Hamuliakovo", "Šamorín"),
    ("Hamuliakovo", "Rovinka"),
    ("Šamorín", "Rovinka"),
)


def reports(source):
    def dataset(key):
        text = source.split("var " + key + " =", 1)[1].lstrip()
        return json.JSONDecoder().raw_decode(text)[0]

    icons = dataset("mapObjectsIcons")
    details = dataset("mapObjectsDetails")
    rows = {}
    for layer in ("situations.all", "surface.status"):
        for marker in icons.get(layer, []):
            # SSC map coordinates in metres (UTM zone 34N), Bratislava to Šamorín.
            if not (
                (199000 <= marker["x"] <= 222000 and 5333000 <= marker["y"] <= 5347000)
                or (214000 <= marker["x"] <= 229500 and 5322000 <= marker["y"] <= 5335000)
            ):
                continue
            obj = details[marker["domain"]].get(marker["guid"])
            if not obj:
                continue
            title, body = plain(obj["header"]), plain(obj["content"])
            if title and body:
                rows[title, body] = Card(
                    title, body, "Obmedzenie" if layer == "situations.all" else "Vozovka"
                )
    if "surface.status" not in icons:
        raise ValueError
    return list(rows.values())


@dataclass(frozen=True)
class Trip:
    minutes: int
    delay: int | None
    km: float
    at: float | None

    @property
    def duration_label(self):
        prefix = "cca " if self.at is None else ""
        return f"{prefix}{self.minutes} min"


# OSRM driving table for PLACES in seconds and metres. © OpenStreetMap contributors.
# Direction matters even for the same two towns. Source and coordinates in PREHLAD.md.
_BASELINE = {
    ("Hamuliakovo", "Bratislava"): (1522.9, 25722.2),
    ("Bratislava", "Hamuliakovo"): (1547.7, 28203.1),
    ("Šamorín", "Bratislava"): (1328, 24100.5),
    ("Bratislava", "Šamorín"): (1293.8, 25885.5),
    ("Rovinka", "Bratislava"): (1032, 16997.4),
    ("Bratislava", "Rovinka"): (1037.1, 19261.8),
    ("Hamuliakovo", "Šamorín"): (564.1, 5990.5),
    ("Šamorín", "Hamuliakovo"): (563.1, 5627.1),
    ("Hamuliakovo", "Rovinka"): (726.2, 7427.4),
    ("Rovinka", "Hamuliakovo"): (728.5, 7427.4),
    ("Šamorín", "Rovinka"): (853.2, 10531.2),
    ("Rovinka", "Šamorín"): (834, 10342.5),
}


def trip_for(routes, pair, now):
    """Use only recent TomTom measurements. Local estimates have no timestamp or delay."""
    live = routes.get(pair)
    if live and live.at is not None and 0 <= now - live.at < 1800:
        return live
    seconds, metres = _BASELINE[pair]
    return Trip(round(seconds / 60), None, metres / 1000, None)


def travel(a, b, key):
    coords = PLACES[a] + ":" + PLACES[b]
    params = urlencode(
        dict(
            key=key, traffic="true", travelMode="car", routeType="fastest", routeRepresentation="summaryOnly"
        )
    )
    url = "https://api.tomtom.com/routing/1/calculateRoute/" + coords + "/json?" + params
    s = json.loads(fetch(url))["routes"][0]["summary"]
    duration, length = s["travelTimeInSeconds"], s["lengthInMeters"]
    if not all(type(v) in (int, float) and 0 < v <= 500000 for v in (duration, length)):
        raise ValueError
    delay = s.get("trafficDelayInSeconds")
    delay_min = round(delay / 60) if type(delay) in (int, float) and 0 <= delay <= duration else None
    return Trip(max(1, round(duration / 60)), delay_min, length / 1000, time.time())


def run_traffic(cfg, state):
    key = cfg.tomtom_key.strip() if isinstance(cfg.tomtom_key, str) else ""
    state.has_routing = bool(key)
    last = 0
    while not state.stop_event.is_set():
        state.traffic_wake.clear()
        try:
            rows = reports(fetch(ROAD_URL))
            with state.lock:
                state.road_reports = rows
                state.roads_at = time.time()
                state.roads_error = ""
        except ERRORS:
            state.roads_error = "Obnova zlyhala"
        state.bump()
        if key and (not last or time.monotonic() - last >= 300):
            last = time.monotonic()
            error = ""
            for a, b in LEGS:
                for pair in ((a, b), (b, a)):
                    if state.stop_event.is_set():
                        return
                    try:
                        trip = travel(*pair, key)
                    except HTTPError as exc:
                        error = {401: "Skontroluj kľúč", 403: "Prístup zamietnutý", 429: "Limit TomTom"}.get(
                            exc.code, "Chyba TomTom"
                        )
                        break
                    except ERRORS:
                        error = "Údaje sú neúplné"
                        continue
                    with state.lock:
                        state.routes[pair] = trip
                        state.generation += 1
                    if state.stop_event.wait(0.3):
                        return
                else:
                    continue
                break
            state.routes_error = error
            state.bump()
        state.traffic_wake.wait(900)
