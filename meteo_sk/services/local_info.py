"""Public Slovak road reports, travel times and CINEMAX release lists."""

from dataclasses import dataclass
import datetime
import html
from http.client import HTTPException
import json
import re
import time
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
