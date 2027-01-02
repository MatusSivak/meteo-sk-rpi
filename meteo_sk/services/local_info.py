"""Public Slovak road reports, travel times and CINEMAX release lists."""

from dataclasses import dataclass
import datetime
import html
from http.client import HTTPException
import json
import re
import time
from urllib.request import Request, urlopen


@dataclass(frozen=True)
class Card:
    title: str
    body: str
    tag: str = ""
    link: str = ""


def plain(value):
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", value)).split())


def fetch(url, limit=1_500_000):
    with urlopen(Request(url, headers={"User-Agent":"Mozilla/5.0 (Meteo SK personal dashboard)", "Accept":"application/json,text/html,*/*"}), timeout=8) as response:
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


# Public programme endpoints of the two venues, not an all-Slovakia chart.
TULI = "https://www.tulicinema.com/"
AUPARK = "https://www.cinemacity.sk/cinemas/aupark/1010"
AUPARK_API = ("https://www.cinemacity.sk/sk/data-api-service/v1/quickbook/10105/"
              "film-events/in-cinema/1010/at-date/")
VENUE_LABEL = "Tuli Cinema · x-bionic / Aupark"


def upcoming_week(cards, today):
    end = today + datetime.timedelta(days=7)
    return [card for card in cards if today.isoformat() <= card.tag <= end.isoformat()]


def _programme_cards(events, now, venue):
    """Deduplicate by venue/film and keep the first published, future screening."""
    rows = {}
    for when, ident, title, minutes, link in sorted(events):
        if not now <= when < datetime.datetime.combine(now.date()+datetime.timedelta(days=8), datetime.time()):
            continue
        if not title or ident in rows:
            continue
        body = f"{venue}  •  {when.strftime('%d.%m. %H:%M')}"
        if minutes:
            body += f"  •  {minutes} min"
        rows[ident] = Card(title[:180], body, when.date().isoformat(), link)
    return list(rows.values())


def tuli_programme(source, now):
    # The cinema publishes day tabs and all film/showtime rows in the HTML.
    # Only use the programme table, not recommendations or promotional banners.
    table = source.split('programovaTabulka',1)
    if len(table) != 2 or '<!--/program_resp-->' not in table[1]:
        raise ValueError("Missing Tuli programme")
    table = table[1].split('<!--/program_resp-->',1)[0]
    dates = {}
    for day_id, day_value, month_value in re.findall(
            r'data-den="(\d+)".*?<span>\s*(\d{1,2})\.(\d{1,2})\.\s*</span>', table, re.S):
        for year in (now.year-1, now.year, now.year+1):
            try:
                date = datetime.date(year,int(month_value),int(day_value))
            except ValueError:
                continue
            if now.date() <= date <= now.date()+datetime.timedelta(days=7):
                dates[day_id] = date
    events = []
    for day_id, contents in re.findall(r'<div class="items" id="den_(\d+)"[^>]*>(.*?)<!--/items-->',table,re.S):
        date = dates.get(day_id)
        if date is None:
            continue
        for item in contents.split('<!--/item-->'):
            match = re.search(r'<h2>\s*<a href="(/klient-851/kino-236/stranka-\d+/film-\d+)">(.*?)</a>\s*</h2>',item,re.S)
            if not match:
                continue
            ident = match[1].rsplit("-",1)[-1]
            title = plain(re.sub(r'<small>.*?</small>','',match[2],flags=re.S))
            runtime = re.search(r'class="eventlenght">\s*(\d+)',item)
            times = item.split('<div class="times">',1)[-1]
            for hour, minute in re.findall(r'(?:</i>|>)([01]?\d|2[0-3]):([0-5]\d)\s*</(?:a|span)>',times):
                when = datetime.datetime.combine(date,datetime.time(int(hour),int(minute)))
                events.append((when,ident,title,runtime[1] if runtime else "",TULI.rstrip("/")+match[1]))
    return _programme_cards(events,now,"x-bionic · Tuli")


def aupark_events(payload, expected_day):
    body = payload["body"]
    films = {str(f["id"]):f for f in body["films"]}
    events = []
    for e in body["events"]:
        if str(e.get("cinemaId"))!="1010" or e.get("businessDay")!=expected_day.isoformat():
            continue
        film = films.get(str(e.get("filmId")))
        if not film:
            continue
        when = datetime.datetime.fromisoformat(e["eventDateTime"])
        if when.tzinfo is not None:
            from zoneinfo import ZoneInfo
            when=when.astimezone(ZoneInfo("Europe/Bratislava")).replace(tzinfo=None)
        link = str(film.get("link") or "")
        if not re.fullmatch(r"https://www\.cinemacity\.sk/films/[a-zA-Z0-9-]+/[a-zA-Z0-9]+",link):
            link = AUPARK
        duration=film.get("length")
        events.append((when,str(film["id"]),plain(str(film.get("name") or "")),
                       str(duration) if type(duration) is int and 0<duration<600 else "",link))
    return events


def current_programme(now):
    rows, errors, success = [], [], 0
    try:
        rows.extend(tuli_programme(fetch(TULI), now))
        success+=1
    except ERRORS:
        errors.append("Tuli")
    # Site's own cinema-specific read-only JSON programme, up to 8 calendar days.
    events, days = [], 0
    for offset in range(8):
        date = now.date()+datetime.timedelta(days=offset)
        try:
            events.extend(aupark_events(json.loads(fetch(AUPARK_API+date.isoformat()+"?attr=&lang=sk_SK")),date))
            days+=1
        except ERRORS:
            continue
    if days:
        success+=1
        rows.extend(_programme_cards(events,now,"Aupark"))
    if days<8:
        errors.append("Aupark" if not days else "Aupark (časť programu)")
    if not success:
        raise ValueError("No programme source available")
    # Per-cinema cards intentionally remain separate, even for the same film.
    rows.sort(key=lambda card: (card.tag,card.body.split("  •  ")[1],card.title))
    return rows, ("Neúplné: "+", ".join(errors)) if errors else ""


def run_releases(state):
    from zoneinfo import ZoneInfo
    while not state.stop_event.is_set():
        state.releases_wake.clear()
        now = datetime.datetime.now(ZoneInfo("Europe/Bratislava")).replace(tzinfo=None)
        for tab in range(2):
            if state.stop_event.is_set():
                return
            try:
                if tab == 0:
                    data = upcoming_week(films(fetch(CINEMA+"pripravujeme"),True),now.date())
                    error = ""
                else:
                    data,error = current_programme(now)
            except ERRORS:
                data,error = None,"Obnova zlyhala"
            with state.lock:
                if data is not None:
                    state.releases[tab] = data
                    state.release_times[tab] = time.time()
                state.release_errors[tab] = error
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
