"""Home, local alerts, road conditions and cinema premieres for the 480×320 display."""

import datetime as dt
from functools import lru_cache
import time

from PIL import ImageDraw
import qrcode

from ...constants import (
    VIEW_FRAME,
    VIEW_HOME,
    VIEW_INBOX,
    VIEW_TRAFFIC,
    VIEW_RELEASES,
    VIEW_TONIGHT,
    VIEW_CLOCK,
    VIEW_WEATHER,
    VIEW_INTERNET,
    VIEW_CALENDAR,
    VIEW_PRINTER_CAM,
    VIEW_RADAR_LOCAL,
    VIEW_WASTE, VIEW_NAMES,
    weekday_sk,
    wmo_label_sk,
)
from ...services.local_info import Card
from ...presentation import home_priorities, view_freshness
from ...services.commute import BA, LOCAL, LOCAL_ROAD, R7, ROUTES, snapshot, departure, route_card
from ..theme import (
    HitZone,
    M_TXT,
    M_TXT_SUB,
    M_AMBER,
    M_MINT,
    M_ACCENT,
    M_CORAL,
    M_PURPLE, M_TEAL,
    draw_text,
    draw_glass_surface,
    draw_weather_icon,
    make_ambient_bg,
)
from ..theme import draw_modern_dock
from .media_view import _lines
from .frame_view import widget


def base(canvas):
    canvas.paste(
        make_ambient_bg(
            "dashboard",
            base=(8, 15, 28),
            glows=(
                (32, 26, 312, (24, 78, 130), 114),
                (461, 80, 224, (16, 109, 91), 70),
            ),
        )
    )
    return ImageDraw.Draw(canvas)


def line(d, x, y, text, width=300, size=14, color=M_TXT, weight="semibold", anchor="lm"):
    draw_text(d, (x, y), _lines(text, size, width, 1, weight)[0], size, color, weight, anchor)


def panel(canvas, box, color=M_ACCENT, active=False):
    draw_glass_surface(
        canvas,
        box,
        radius=13,
        fill=(*color, 44 if active else 18),
        border=(*color, 94 if active else 38),
        shadow=False,
    )


def draw_badge(canvas, x, y, items):
    count = sum(item.unread for item in items)
    if count:
        d = ImageDraw.Draw(canvas)
        d.ellipse((x - 10, y - 10, x + 10, y + 10), fill=M_CORAL)
        draw_text(d, (x, y), str(count), 11, M_TXT, "bold", "mm")


def trip_color(trip):
    if trip.delay is None:
        return M_ACCENT
    return M_CORAL if trip.delay >= 10 else M_AMBER if trip.delay else M_MINT


def render_home(canvas, s, hits, favorites=(), icon=None, accents=()):
    d = base(canvas)
    now = dt.datetime.now(LOCAL)
    ts = now.timestamp()
    with s.lock:
        fc = s.forecast
        notices = list(s.notices)
        net = s.net_stats
        speed = s.speed_samples[-1] if s.speed_samples else None
        ps = s.printer_status
        trips = snapshot(s.routes, ts)
        trip = trips[BA]
        movie = next(iter(s.tonight[0]), None)
        episode = next((e for e in s.tonight[1] if e.tag), None)
        event = min((e for e in s.calendar.events if e.end_ts > ts), key=lambda e: e.start_ts, default=None)
        configured = s.calendar.configured
        place = s.place_name
        cycling = s.auto_cycle
        priorities = home_priorities(s, canvas.info["navigation_order"], ts)
        key = tuple((p["target"], p["title"]) for p in priorities)
        if key != s.home_priority_key:
            s.home_priority_key, s.home_priority_index = key, 0
        index = s.home_priority_index % max(1, len(priorities))
        weather_age = view_freshness(s, VIEW_WEATHER, ts)

    def link(box, target):
        if target in canvas.info["navigation_order"]:
            if target == VIEW_TONIGHT:
                hits.append(HitZone(*box, "home_tonight", int(movie is None and episode is not None)))
            else:
                hits.append(HitZone(*box, "goto", target))

    # Time and temperature are the two glanceable numbers; both open their details.
    panel(canvas, (10, 8, 205, 94), M_ACCENT, True)
    line(d, 22, 23, weekday_sk(now.weekday(), True) + "  •  " + now.strftime("%d. %m."), 174, 13, M_TXT_SUB)
    draw_text(d, (20, 61), now.strftime("%H:%M"), 56, M_TXT, "display_semibold", "lm")
    hits.append(HitZone(10, 8, 205, 94, "goto", VIEW_CLOCK))
    panel(canvas, (211, 8, 405, 94), M_TEAL if fc.valid else M_ACCENT)
    line(d, 220, 22, place, 111, 12, M_TXT_SUB)
    line(d, 397, 22, weather_age["text"], 85, 10, M_AMBER if weather_age["tone"] == "warning" else M_TXT_SUB, "medium", "rm")
    if fc.valid:
        draw_weather_icon(canvas, 245, 60, fc.wmo, fc.is_day, size=48)
    line(d, 271, 48, f"{fc.temp:.1f}°".replace(".", ",") if fc.valid else "—", 126, 30, M_TXT, "bold")
    line(d, 271, 77, wmo_label_sk(fc.wmo, fc.is_day) if fc.valid else "Čakám na dáta", 126, 12, M_TXT_SUB)
    link((211, 8, 405, 94), VIEW_WEATHER)
    panel(canvas, (412, 8, 470, 94), M_ACCENT)
    x, y = 441, 43
    d.arc((x - 9, y - 12, x + 9, y + 6), 180, 360, fill=M_TXT, width=2)
    d.line([(x - 8, y - 3), (x - 11, y + 7), (x + 11, y + 7), (x + 8, y - 3)], fill=M_TXT, width=2)
    d.ellipse((x - 2, y + 10, x + 2, y + 13), fill=M_TXT)
    draw_text(d, (441, 76), "Oznamy", 10, M_TXT_SUB, "medium", "mm")
    draw_badge(canvas, 458, 19, notices)
    link((412, 8, 470, 94), VIEW_INBOX)

    if net.get("online") is False:
        network = "Výpadok"
    elif speed and speed.mbps is not None and ts - speed.at <= s.internet_interval * 2 + 120:
        network = f"{speed.mbps:.1f} Mb/s".replace(".", ",")
    else:
        network = "Online" if net.get("online") else "—"
    printing = (
        {
            "printing": f"{ps.progress:.0f} %",
            "paused": "Pauza",
            "preparing": "Príprava",
            "complete": "Hotovo",
            "error": "Chyba",
        }.get(ps.state, "Pripravená")
        if ps.online
        else "Offline"
    )
    morning = (
        s.dynamic_home
        and s.commute.plan
        and now.weekday() < 5
        and "05:00" <= now.strftime("%H:%M") < s.commute.arrival
        and VIEW_TRAFFIC in canvas.info["navigation_order"]
    )
    evening = s.dynamic_home and now.hour >= 18 and VIEW_TONIGHT in canvas.info["navigation_order"]
    internet = ("Internet", network, M_CORAL if network == "Výpadok" else M_ACCENT, VIEW_INTERNET)
    if morning:
        route, _, leave = departure(s.commute, trips, now)
        trip = trips[route]
        internet = ("Odchod • " + s.commute.arrival, leave, M_MINT, VIEW_TRAFFIC)
    else:
        route = BA
    for i, (name, value, color, target) in enumerate(
        (
            internet,
            (route.city, trip.duration_label, trip_color(trip), VIEW_TRAFFIC),
            ("3D tlač", printing, M_AMBER, VIEW_PRINTER_CAM),
        )
    ):
        x = 12 + 155 * i
        box = (x, 101, x + 146, 166)
        if i==2 and VIEW_FRAME in canvas.info["navigation_order"] and widget(canvas,s.frame,box):
            link(box,VIEW_FRAME)
            continue
        panel(canvas, box, color)
        line(d, x + 12, 116, name, 120, 12, M_TXT_SUB)
        line(d, x + 12, 143, value, 124, 22, color, "bold")
        link(box, target)
    if event:
        start = dt.datetime.fromtimestamp(event.start_ts, LOCAL)
        prefix = "" if start.date() == now.date() else start.strftime("%d.%m. ")
        when = (
            "Teraz"
            if event.start_ts <= ts
            else prefix + ("Celý deň" if event.all_day else start.strftime("%H:%M"))
        )
        title = event.summary
    else:
        when = "Kalendár"
        title = "Žiadne ďalšie udalosti" if configured else "Kalendár nie je nastavený"
    if evening:
        tomorrow = now.date() + dt.timedelta(days=1)
        next_event = min(
            (e for e in s.calendar.events if dt.datetime.fromtimestamp(e.start_ts, LOCAL).date() == tomorrow),
            key=lambda e: e.start_ts,
            default=None,
        )
        when = "Zajtra"
        title = "Bez udalostí" if configured else "Kalendár nie je nastavený"
        if next_event:
            title = (
                ""
                if next_event.all_day
                else dt.datetime.fromtimestamp(next_event.start_ts, LOCAL).strftime("%H:%M  ")
            ) + next_event.summary
    newest = next((item for item in notices if item.unread), None)
    tip = (
        movie.title
        if movie
        else (episode.title + "  •  " + episode.tag if episode else "Filmy a moje seriály")
    )
    if priorities:
        item = priorities[index]
        color = {"danger": M_CORAL, "warning": M_AMBER, "good": M_MINT, "info": M_ACCENT}[item["tone"]]
        box = (12, 173, 468, 225)
        panel(canvas, box, color, True)
        d.rounded_rectangle((20, 183, 24, 215), 2, fill=color)
        line(d, 32, 187, item["title"], 367, 15, color, "bold")
        line(d, 32, 209, item["detail"], 365, 16, M_TXT)
        link(box, item["target"])
        if len(priorities) > 1:
            draw_glass_surface(canvas, (409, 177, 464, 221), radius=9, fill=(*color,32), border=(*color,90), shadow=False)
            draw_text(d, (436, 190), f"{index+1}/{len(priorities)}", 12, color, "bold", "mm")
            draw_text(d, (436, 209), "›", 18, color, "bold", "mm")
            hits.append(HitZone(405, 173, 468, 225, "priority_next"))
        else:
            draw_text(d, (452, 199), "›", 18, color, "bold", "mm")
    else:
        for i, (label, text, color, target) in enumerate(
            (
                (when, title, M_PURPLE, VIEW_CALENDAR),
                ("Na večer", tip, M_MINT, VIEW_TONIGHT)
                if evening
                else (
                    newest.title if newest else "Oznamy",
                    newest.body.split(" • ")[0].strip() if newest else "Žiadne nové oznamy",
                    M_AMBER if newest else M_MINT,
                    VIEW_INBOX,
                ),
            )
        ):
            x = 12 + i * 233
            box = (x, 173, x + 223, 225)
            panel(canvas, box, color, target == VIEW_INBOX and bool(newest))
            line(d, x + 12, 187, label, 185, 12, color)
            line(d, x + 12, 209, text, 185, 14, M_TXT)
            draw_text(d, (x + 213, 209), "›", 17, M_TXT_SUB, "medium", "mm")
            link(box, target)
    # Pinned destinations share the same selection as the web portal.
    if favorites:
        gap = 6
        width = (456 - gap * (len(favorites) - 1)) // len(favorites)
        for i, target in enumerate(favorites):
            x = 12 + i * (width + gap)
            box = (x, 233, x + width, 279)
            panel(canvas, box, accents[target] if accents else M_ACCENT)
            if icon:
                icon(canvas, target, x + 18, 256, accents[target])
            title = VIEW_NAMES[target]
            line(d, x + 37, 256, title, width - 43, 11, M_TXT, "semibold")
            link(box, target)
    draw_modern_dock(
        canvas,
        VIEW_HOME,
        cycling,
        hits,
        "Hodiny",
        f"goto_{VIEW_CLOCK}",
        M_MINT,
    )


def pager(canvas, d, hits, page, total):
    if total <= 1:
        return
    for x, label, delta in ((343, "‹", -1), (447, "›", 1)):
        panel(canvas, (x - 21, 6, x + 21, 42))
        draw_text(d, (x, 23), label, 23, M_TXT, "medium", "mm")
        hits.append(HitZone(x - 22, 0, x + 22, 47, "page", (page + delta) % total))
    draw_text(d, (395, 24), f"{page + 1}/{total}", 12, M_TXT, "semibold", "mm")


def render_inbox(canvas, s, hits):
    d = base(canvas)
    with s.lock:
        notices = list(s.notices)
        total = max(1, (len(notices) + 3) // 4)
        page = s.inbox_page % total
    line(d, 14, 24, "Oznamy", 140, 22)
    line(d, 125, 25, f"Nové  {sum(n.unread for n in notices)}", 130, 14, M_MINT)
    pager(canvas, d, hits, page, total)
    if not notices:
        draw_text(d, (240, 150), "Zatiaľ žiadne udalosti", 17, M_TXT_SUB, "medium", "mm")
    colors = {VIEW_INTERNET: M_ACCENT, VIEW_WEATHER: M_AMBER, VIEW_WASTE: M_MINT, VIEW_RADAR_LOCAL: M_AMBER}
    for i, n in enumerate(notices[page * 4 : page * 4 + 4]):
        y = 51 + i * 57
        col = colors.get(n.target, M_PURPLE) if n.unread else M_TXT_SUB
        box = (12, y, 468, y + 51)
        panel(canvas, box, col)
        if n.unread:
            d.ellipse((23, y + 21, 31, y + 29), fill=col)
        line(d, 43, y + 16, n.title, 310, 15, M_TXT if n.unread else M_TXT_SUB)
        line(d, 43, y + 36, n.body, 400, 12, col, "medium")
        line(d, 454, y + 16, time.strftime("%H:%M", time.localtime(n.at)), 69, 12, M_TXT_SUB, "medium", "rm")
        hits.append(HitZone(*box, "notice", n))
    draw_modern_dock(canvas, VIEW_INBOX, s.auto_cycle, hits, "Prečítané", "read_all", M_MINT)


@lru_cache(maxsize=6)
def qr_code(link):
    code = qrcode.QRCode(box_size=1, border=4)
    code.add_data(link)
    code.make(fit=True)
    code.box_size = 206 // (code.modules_count + 8)
    return code.make_image().convert("RGB")


def show_card(canvas, d, hits, card, vid, s_tab=0):
    panel(canvas, (12, 6, 104, 43), M_ACCENT, True)
    draw_text(d, (58, 24), "‹  Späť", 14, M_TXT, "semibold", "mm")
    hits.append(HitZone(0, 0, 115, 49, "info_card", None))
    line(
        d,
        462,
        24,
        ("TVmaze" if s_tab else "TMDB  •  JustWatch")
        if vid == VIEW_TONIGHT
        else ("Tuli / Aupark" if "Tuli" in card.body or "Aupark" in card.body else "CINEMAX")
        if vid == VIEW_RELEASES
        else ("Google Maps" if card.link else "SSC  •  zjazdnost.sk"),
        285,
        13,
        M_TXT_SUB,
        "medium",
        "rm",
    )
    width = 225 if card.link else 444
    y = 67
    if card.link:
        image = qr_code(card.link)
        canvas.paste(image, (357 - image.width // 2, 165 - image.height // 2))
    for label in _lines(card.title, 17, width, 3, "bold"):
        draw_text(d, (17, y), label, 17, M_TXT, "bold", "lm")
        y += 21
    y += 7
    if card.tag:
        label = dt.date.fromisoformat(card.tag).strftime("%d. %m. %Y") if vid == VIEW_RELEASES else card.tag
        line(d, 17, y, label, width, 14, M_MINT)
        y += 23
    for label in _lines(card.body, 13, width, max(1, ((223 if card.link else 278) - y) // 17)):
        draw_text(d, (17, y), label, 13, M_TXT_SUB, "medium", "lm")
        y += 17
    if card.link:
        line(d, 17, 253, "Naskenuj QR kód mobilom", 226, 13, M_ACCENT)
    draw_modern_dock(canvas, vid, False, hits, "Späť", "info_card", M_ACCENT)


def draw_routes(canvas, d, s, hits):
    now = dt.datetime.now(LOCAL)
    trips = snapshot(s.routes, now.timestamp())
    if s.commute.plan:
        route, trip, leave = departure(s.commute, trips, now)
        text = "Vyraz teraz" if leave == "Teraz" else f"Odchod {leave}"
        panel(canvas, (282, 6, 468, 42), M_MINT)
        line(d, 375, 24, text, 182, 14, M_MINT, "bold", "mm")
        plan = route_card(route, trip)
        body = f"Po – Pi  •  príchod {s.commute.arrival}  •  rezerva {s.commute.buffer} min. " + plan.body
        hits.append(HitZone(279, 0, 479, 47, "info_card", Card(plan.title, body, text, plan.link)))
    diff = trips[R7].minutes - trips[LOCAL_ROAD].minutes
    line(d, 16, 59, "Z Hamuliakova", 160, 12, M_TXT_SUB)
    comparison = "Rovinka  •  rovnaký čas"
    if diff:
        comparison = ("Kalinkovo" if diff > 0 else "R7") + f"  •  o {abs(diff)} min skôr"
    line(d, 464, 59, comparison, 290, 13, M_MINT, "semibold", "rm")
    for i, route in enumerate(ROUTES):
        y = 73 + i * 46
        trip = trips[route]
        better = (route == LOCAL_ROAD and diff > 0) or (route == R7 and diff < 0)
        if better:
            panel(canvas, (9, y, 471, y + 44), M_MINT)
        title = route.city + ("  •  " + route.via if route.via else "")
        line(d, 18, y + 13, title, 322, 15, M_MINT if better else M_TXT)
        detail = trip.details if trip.at else f"{trip.km:.1f} km  •  bez premávky".replace(".", ",")
        line(d, 18, y + 32, detail, 315, 12, M_TXT_SUB, "medium")
        line(d, 464, y + 21, trip.duration_label, 126, 19, trip_color(trip), "bold", "rm")
        hits.append(HitZone(8, y, 471, y + 45, "info_card", route_card(route, trip)))
    times = [trip.at for trip in trips.values() if trip.at]
    source = "OSRM • © OpenStreetMap" if len(times) < 4 else "TomTom"
    if times and len(times) < 4:
        source = "TomTom + " + source
    note = s.routes_error or (
        "Obnovené " + dt.datetime.fromtimestamp(min(times), LOCAL).strftime("%H:%M")
        if times
        else "Čakám na TomTom…"
        if s.has_routing
        else "Odhady bez kolón"
    )
    line(d, 15, 270, source, 235, 11, M_TXT_SUB)
    line(
        d,
        465,
        270,
        "Ukážka" if s.demo else note,
        212,
        11,
        M_AMBER if s.routes_error else M_TXT_SUB,
        "medium",
        "rm",
    )
    draw_modern_dock(canvas, VIEW_TRAFFIC, s.auto_cycle, hits, "Obnoviť", "update_list", M_ACCENT)


def render_list(canvas, s, hits, vid):
    d = base(canvas)
    cinema = vid == VIEW_RELEASES
    tonight = vid == VIEW_TONIGHT
    if s.info_card:
        return show_card(canvas, d, hits, s.info_card, vid, s.tonight_tab)
    with s.lock:
        if tonight:
            tab, page = s.tonight_tab, s.tonight_page
            labels, action = ("Tipy na večer", "Moje seriály"), "tonight_tab"
            rows, error = s.tonight[tab], s.tonight_notes[tab]
            updated = 0
            source = "TVmaze  •  pôvodné vysielanie" if tab else "TMDB  •  JustWatch  •  SK"
        elif cinema:
            tab, page = s.release_tab, s.release_page
            labels, action = ("Premiéry · týždeň", "Teraz hrajú"), "release_tab"
            rows, updated, error = s.releases[tab], s.release_times[tab], s.release_errors[tab]
            if not tab:
                from ...services.local_info import upcoming_week
                rows = upcoming_week(rows,dt.datetime.now(LOCAL).date())
            source = "Tuli Cinema / Aupark" if tab else "CINEMAX · 7 dní"
        else:
            tab, page = s.traffic_tab, s.traffic_page
            labels, action = ("Hlásenia", "Moje cesty"), "road_tab"
            rows, updated, error = s.road_reports, s.roads_at, s.roads_error
            source = "SSC  •  Bratislava – Šamorín"
        if updated and time.time() - updated > (86400 if cinema else 3600):
            rows, error = [], "Údaje sú neaktuálne"
        total = max(1, (len(rows) + 3) // 4)
        page %= total
    accent = M_PURPLE if cinema else M_MINT if tonight else M_ACCENT
    for i, label in enumerate(labels):
        x = 12 + 135 * i
        if tab == i:
            panel(canvas, (x, 6, x + 129, 42), accent, True)
        draw_text(d, (x + 64, 24), label, 15, M_TXT if tab == i else M_TXT_SUB, "semibold", "mm")
        hits.append(HitZone(x, 0, x + 130, 46, action, i))
    if vid == VIEW_TRAFFIC and tab == 1:
        return draw_routes(canvas, d, s, hits)
    pager(canvas, d, hits, page, total)
    if not rows:
        line(
            d,
            240,
            146,
            error or (("Žiadne zverejnené filmy" if cinema else "Bez hlásení v oblasti") if updated else "Načítavam…"),
            450,
            16,
            M_TXT_SUB,
            "medium",
            "mm",
        )
    for i, row in enumerate(rows[page * 4 : page * 4 + 4]):
        y = 53 + i * 50
        if i:
            d.line((16, y - 2, 464, y - 2), fill=(41, 61, 83))
        tag = (dt.date.fromisoformat(row.tag).strftime("%d. %m.") if row.tag else "") if cinema else row.tag
        color = accent if cinema or tonight else M_AMBER if tag == "Obmedzenie" else M_MINT
        line(d, 16, y + 12, row.title, 328 if tag else 442, 15)
        line(d, 16, y + 32, row.body, 441, 12, M_TXT_SUB, "medium")
        if tag:
            line(d, 464, y + 12, tag, 118, 13, color, "semibold", "rm")
        hits.append(HitZone(8, y - 1, 471, y + 47, "info_card", row))
    note = error or (
        "Obnovené " + time.strftime("%H:%M", time.localtime(updated))
        if updated
        else ""
        if tonight
        else "Načítavam…"
    )
    line(d, 16, 267, source, 237, 11, M_TXT_SUB, "medium")
    line(
        d,
        464,
        267,
        "Ukážka" if s.demo else (note if rows else ""),
        205,
        11,
        M_AMBER if error else M_TXT_SUB,
        "medium",
        "rm",
    )
    draw_modern_dock(canvas, vid, s.auto_cycle, hits, "Obnoviť", "update_list", accent)
