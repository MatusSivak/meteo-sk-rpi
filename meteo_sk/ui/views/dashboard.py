"""Home, local alerts, road conditions and cinema premieres for the 480×320 display."""

import datetime as dt
from functools import lru_cache
import time

from PIL import ImageDraw
import qrcode

from ...constants import (
    VIEW_HOME,
    VIEW_INBOX,
    VIEW_TRAFFIC,
    VIEW_RELEASES,
    VIEW_CLOCK,
    VIEW_WEATHER,
    VIEW_INTERNET,
    VIEW_CALENDAR,
    VIEW_PRINTER_CAM,
    VIEW_RADAR_LOCAL,
    VIEW_WASTE,
    weekday_sk,
    wmo_label_sk,
)
from ...services.local_info import LEGS, PLACES, Card
from ..theme import (
    HitZone,
    M_TXT,
    M_TXT_SUB,
    M_AMBER,
    M_MINT,
    M_ACCENT,
    M_CORAL,
    M_PURPLE,
    draw_text,
    draw_glass_surface,
    draw_weather_icon,
    make_ambient_bg,
)
from ..theme import draw_modern_dock
from .media_view import _lines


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


def render_home(canvas, s, hits):
    d = base(canvas)
    now = dt.datetime.now()
    ts = now.timestamp()
    with s.lock:
        fc = s.forecast
        notices = list(s.notices)
        net = s.net_stats
        speed = s.speed_samples[-1] if s.speed_samples else None
        ps = s.printer_status
        trip = s.routes.get(LEGS[0])
        reports = sum(row.tag == "Obmedzenie" for row in s.road_reports)
        traffic_label = "Obmedzenia"
        traffic_value = (
            str(reports) if s.roads_at and 0 <= ts - s.roads_at < 1800 and not s.roads_error else "—"
        )
        traffic_color = M_AMBER if reports else M_MINT
        if trip and 0 <= ts - trip.at < 1800:
            traffic_label = "Do Bratislavy"
            traffic_value = f"{trip.minutes} min"
            traffic_color = M_CORAL if trip.delay >= 10 else M_AMBER if trip.delay else M_MINT
        event = min((e for e in s.calendar.events if e.end_ts > ts), key=lambda e: e.start_ts, default=None)
        configured = s.calendar.configured
        place = s.place_name
        cycling = s.auto_cycle

    def link(box, target):
        if target in canvas.info["navigation_order"]:
            hits.append(HitZone(*box, "goto", target))

    line(d, 15, 18, weekday_sk(now.weekday(), True) + "  •  " + now.strftime("%d. %m."), 193, 14, M_TXT_SUB)
    draw_text(d, (13, 63), now.strftime("%H:%M"), 59, M_TXT, "display_semibold", "lm")
    link((0, 0, 202, 99), VIEW_CLOCK)
    d.line((206, 16, 206, 85), fill=(59, 78, 98))
    line(d, 220, 19, place, 174, 13, M_MINT)
    if fc.valid:
        draw_weather_icon(canvas, 247, 60, fc.wmo, fc.is_day, size=53)
    line(d, 282, 48, f"{fc.temp:.1f}°".replace(".", ",") if fc.valid else "—", 120, 29, M_TXT, "bold")
    line(d, 282, 77, wmo_label_sk(fc.wmo, fc.is_day) if fc.valid else "Čakám na dáta", 126, 12, M_TXT_SUB)
    link((210, 0, 405, 99), VIEW_WEATHER)
    panel(canvas, (412, 18, 466, 80), M_ACCENT)
    x, y = 439, 48
    d.arc((x - 9, y - 12, x + 9, y + 6), 180, 360, fill=M_TXT, width=2)
    d.line([(x - 8, y - 3), (x - 11, y + 7), (x + 11, y + 7), (x + 8, y - 3)], fill=M_TXT, width=2)
    d.ellipse((x - 2, y + 10, x + 2, y + 13), fill=M_TXT)
    draw_badge(canvas, 457, 22, notices)
    link((406, 0, 479, 96), VIEW_INBOX)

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
    for i, (name, value, color, target) in enumerate(
        (
            ("Internet", network, M_CORAL if network == "Výpadok" else M_ACCENT, VIEW_INTERNET),
            (traffic_label, traffic_value, traffic_color, VIEW_TRAFFIC),
            ("3D tlač", printing, M_AMBER, VIEW_PRINTER_CAM),
        )
    ):
        x = 12 + 155 * i
        box = (x, 101, x + 146, 170)
        panel(canvas, box, color)
        line(d, x + 12, 119, name, 125, 12, M_TXT_SUB)
        line(d, x + 12, 148, value, 128, 20, color, "bold")
        link(box, target)
    if event:
        start = dt.datetime.fromtimestamp(event.start_ts)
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
    newest = next((item for item in notices if item.unread), None)
    for i, (label, text, color, target) in enumerate(
        (
            (when, title, M_PURPLE, VIEW_CALENDAR),
            (
                "Oznamy",
                newest.title + "  •  " + newest.body.split(" • ")[0].strip()
                if newest
                else "Žiadne nové oznamy",
                M_AMBER if newest else M_MINT,
                VIEW_INBOX,
            ),
        )
    ):
        y = 200 + 52 * i
        d.rounded_rectangle((14, y - 14, 17, y + 14), radius=2, fill=color)
        line(d, 27, y, label, 111, 12, color)
        line(d, 139, y, text, 307, 14, M_TXT)
        draw_text(d, (461, y), "›", 19, M_TXT_SUB, "medium", "mm")
        link((10, y - 22, 469, y + 22), target)
    d.line((15, 226, 464, 226), fill=(35, 51, 71))
    draw_modern_dock(
        canvas,
        VIEW_HOME,
        cycling,
        hits,
        "Radar" if VIEW_RADAR_LOCAL in canvas.info["navigation_order"] else None,
        "goto_" + str(VIEW_RADAR_LOCAL),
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


def show_card(canvas, d, hits, card, vid):
    panel(canvas, (12, 6, 104, 43), M_ACCENT, True)
    draw_text(d, (58, 24), "‹  Späť", 14, M_TXT, "semibold", "mm")
    hits.append(HitZone(0, 0, 115, 49, "info_card", None))
    line(
        d,
        462,
        24,
        "CINEMAX" if vid == VIEW_RELEASES else ("Google Maps" if card.link else "SSC  •  zjazdnost.sk"),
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


def render_list(canvas, s, hits, vid):
    d = base(canvas)
    cinema = vid == VIEW_RELEASES
    if s.info_card:
        return show_card(canvas, d, hits, s.info_card, vid)
    with s.lock:
        tab = s.release_tab if cinema else s.traffic_tab
        travel = not cinema and tab == 1
        reverse = s.traffic_reverse
        rows = s.releases[tab] if cinema else (LEGS if travel else s.road_reports)
        updated = s.release_times[tab] if cinema else s.roads_at
        error = s.release_errors[tab] if cinema else (s.routes_error if travel else s.roads_error)
        routes = s.routes.copy()
        if not travel and updated and time.time() - updated > (86400 if cinema else 3600):
            rows = []
            total = 1
            page = 0
            error = "Údaje sú neaktuálne"
        has_key = s.has_routing
        count = 3 if travel else 4
        total = max(1, (len(rows) + count - 1) // count)
        page = (s.release_page if cinema else s.traffic_page) % total
    labels = ("Premiéry", "Teraz hrajú") if cinema else ("Hlásenia", "Časy jázd")
    accent = M_PURPLE if cinema else M_ACCENT
    for i, label in enumerate(labels):
        x = 12 + 135 * i
        if tab == i:
            panel(canvas, (x, 6, x + 129, 42), accent, True)
        draw_text(d, (x + 64, 24), label, 15, M_TXT if tab == i else M_TXT_SUB, "semibold", "mm")
        hits.append(HitZone(x, 0, x + 130, 46, "release_tab" if cinema else "road_tab", i))
    pager(canvas, d, hits, page, total)
    if not rows:
        draw_text(
            d,
            (240, 146),
            error or ("Bez hlásení v oblasti" if updated else "Načítavam…"),
            16,
            M_TXT_SUB,
            "medium",
            "mm",
        )
    stamps = []
    for i, row in enumerate(rows[page * count : page * count + count]):
        y = 53 + i * (67 if travel else 50)
        if i:
            d.line((16, y - 2, 464, y - 2), fill=(41, 61, 83))
        if travel:
            a, b = row[::-1] if reverse else row
            trip = routes.get((a, b))
            title = f"{a}  →  {b}"
            line(d, 16, y + 18, title, 320, 16)
            if trip and 0 <= time.time() - trip.at < 1800:
                stamps.append(trip.at)
                delay = f"+{trip.delay} min" if trip.delay else "Bez zdržania"
                color = M_CORAL if trip.delay >= 10 else (M_AMBER if trip.delay else M_MINT)
                info = f"{trip.km:.1f} km".replace(".", ",") + "  •  " + delay
                eta = f"{trip.minutes} min"
            else:
                eta = "Mapa  ›"
                color = M_ACCENT
                info = "Otvoriť trasu v mobile" if not has_key else "Čas nie je dostupný"
            line(d, 16, y + 43, info, 315, 13, color)
            line(d, 464, y + 29, eta, 129, 20, color, "bold", "rm")
            row = Card(
                title,
                info,
                eta,
                "https://www.google.com/maps/dir/?api=1&origin="
                + PLACES[a]
                + "&destination="
                + PLACES[b]
                + "&travelmode=driving",
            )
        else:
            tag = (
                (dt.date.fromisoformat(row.tag).strftime("%d. %m.") if row.tag else "") if cinema else row.tag
            )
            color = accent if cinema else M_AMBER if tag == "Obmedzenie" else M_MINT
            line(d, 16, y + 12, row.title, 335 if tag else 442, 15)
            line(d, 16, y + 32, row.body, 441, 12, M_TXT_SUB, "medium")
            if tag:
                line(d, 464, y + 12, tag, 110, 13, color, "semibold", "rm")
        hits.append(HitZone(8, y - 1, 471, y + (62 if travel else 47), "info_card", row))
    source = "CINEMAX Slovensko" if cinema else "SSC  •  Bratislava – Šamorín"
    if travel:
        source = "TomTom" if has_key else "Google Maps"
        updated = min(stamps, default=0)
        if not has_key:
            error = "Časy jázd vyžadujú kľúč TomTom"
    if s.demo:
        error = "Ukážka"
    note = error or (time.strftime("Obnovené  %H:%M", time.localtime(updated)) if updated else "Načítavam…")
    line(d, 16, 267, source, 221, 11, M_TXT_SUB, "medium")
    line(d, 464, 267, note, 239, 11, M_AMBER if error else M_TXT_SUB, "medium", "rm")
    draw_modern_dock(
        canvas,
        vid,
        s.auto_cycle,
        hits,
        "Otočiť" if travel else "Obnoviť",
        "reverse" if travel else "update_list",
        accent,
    )
