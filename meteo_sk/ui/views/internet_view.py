"""Internet download history. Missing and failed tests break the line."""

import math
import time

from PIL import Image, ImageDraw

from ...constants import VIEW_INTERNET
from ...state import AppState
from ..charting import select_zone, cursor_line, cursor_point, readable
from ..theme import (
    HitZone,
    M_ACCENT,
    M_AMBER,
    M_CORAL,
    M_MINT,
    M_TXT,
    M_TXT_SUB,
    draw_glass_surface,
    draw_modern_dock,
    draw_text,
    make_ambient_bg,
)


def speed(value):
    return "—" if value is None else f"{value:.1f}".replace(".", ",")


def render_internet(canvas: Image.Image, state: AppState, hits: list[HitZone]) -> None:
    with state.lock:
        page = state.net_page
        stats = state.net_stats
        hours = state.internet_hours
        interval = state.internet_interval
        samples = state.speed_samples
        status = state.internet_status
        busy = state.measuring
        enabled = state.internet_enabled
        upload_enabled = state.upload_enabled
        auto = state.auto_cycle
        cursor = state.chart_selection.get("net")

    now = time.time()
    start = now - hours * 3600
    data = [s for s in samples if start <= s.at <= now]
    field = "upload" if page == 1 else "mbps"
    good = [getattr(s, field) for s in data if getattr(s, field) is not None]
    period = f"{hours} h" if hours < 168 else f"{hours // 24} d"
    last = samples[-1] if samples else None
    canvas.paste(
        make_ambient_bg(
            "speed",
            base=(8, 15, 27),
            glows=(
                (60, 75, 220, (22, 107, 111), 92),
                (430, 200, 200, (33, 75, 156), 66),
            ),
        ),
        (0, 0),
    )
    draw = ImageDraw.Draw(canvas)
    for i, label in enumerate(["Príjem", "Upload", "Stav siete"]):
        x = 12 + i * 115
        draw_glass_surface(canvas, (x, 5, x + 109, 42), radius=11,
                           fill=(*M_ACCENT, 45) if i == page else (255,255,255,13),
                           border=(*M_ACCENT, 125) if i == page else (255,255,255,35), shadow=False)
        draw_text(draw, (x + 54, 23), label, 14, M_TXT if page == i else M_TXT_SUB, "semibold", "mm")
        hits.append(HitZone(x, 0, x + 110, 45, "net_tab", i))
    if enabled:
        draw_glass_surface(
            canvas, (369, 6, 468, 41), radius=13, fill=(*M_MINT, 30), border=(*M_MINT, 95), shadow=False
        )
        draw_text(draw, (418, 23), "Meriam…" if busy else "Zmerať", 14, M_MINT, "semibold", "mm")
        if not busy:
            hits.append(HitZone(362, 0, 479, 46, "internet_test"))

    if page == 2:
        network_details(canvas, draw, stats, status, last)
        draw_modern_dock(canvas, VIEW_INTERNET, auto, hits)
        return
    draw_glass_surface(canvas, (12, 49, 468, 122), radius=15, fill=(255, 255, 255, 12), shadow=False)
    for i, (label, value, color) in enumerate(
        (
            ("Posledné", getattr(last, field) if last else None, M_MINT),
            ("Priemer", sum(good) / len(good) if good else None, M_TXT),
            ("Minimum", min(good, default=None), M_TXT_SUB),
            ("Maximum", max(good, default=None), M_ACCENT),
        )
    ):
        x = 69 + i * 114
        draw_text(draw, (x, 68), label, 12, M_TXT_SUB, "medium", "mm")
        draw_text(draw, (x, 97), speed(value), 22, color, "display_semibold", "mm")
    draw_text(draw, (16, 135), "Mb/s", 10, M_TXT_SUB, "medium", "lm")
    left, right, top, bottom = 49, 460, 147, 239
    maximum = max(good, default=10)
    step = 10 ** math.floor(math.log10(max(maximum, 1)))
    ceiling = math.ceil(max(maximum, 1) / step) * step
    for i in range(3):
        y = top + (bottom - top) * i // 2
        draw.line((left, y, right, y), fill=(51, 71, 89))
        draw_text(draw, (left - 7, y), f"{ceiling * (2 - i) / 2:g}", 11, M_TXT_SUB, "medium", "rm")
    for i in range(5):
        x = left + (right - left) * i / 4
        label = time.strftime("%d.%m." if hours >= 168 else "%H:%M", time.localtime(start + i * hours * 900))
        draw_text(draw, (x, 253), label, 11, M_TXT_SUB, "medium", "mm")

    prev = None
    for s in data:
        x = round(left + (right - left) * (s.at - start) / (hours * 3600))
        rate = getattr(s, field)
        if rate is None:
            if page != 1 or upload_enabled:
                draw.line((x, bottom - 5, x, bottom + 1), fill=M_CORAL, width=2)
            prev = None
            continue
        y = round(bottom - (bottom - top) * rate / ceiling)
        if prev and 0 <= s.at - prev[0] < 1.6 * interval:
            draw.line((prev[1], prev[2], x, y), fill=M_MINT, width=2)
        r = 3 if s is last or len(good) < 20 else 1
        draw.ellipse((x - r, y - r, x + r, y + r), fill=M_MINT)
        prev = (s.at, x, y)
    if data:
        select_zone(hits, (12, 129, 468, 259), "net", left, right)
        if cursor is not None:
            target = start + cursor * hours * 3600
            selected = min(data, key=lambda s: abs(s.at-target))
            rate = getattr(selected, field)
            x = round(left + (selected.at-start)/(hours*3600)*(right-left))
            cursor_line(draw, x, top, bottom)
            if rate is not None:
                cursor_point(draw, x, bottom-(bottom-top)*rate/ceiling, M_MINT)
            label = time.strftime("%d.%m. %H:%M", time.localtime(selected.at)) + " • " + (speed(rate)+" Mb/s" if rate is not None else "bez merania")
            draw_glass_surface(canvas, (112, 125, 365, 145), radius=7, fill=(9,17,29,235), border=(*M_MINT, 100), shadow=False)
            readable(ImageDraw.Draw(canvas), label, 239, 135, 243, 11, M_TXT, "mm")
        else:
            draw_text(draw, (240, 135), "Ťukni do grafu", 11, M_TXT_SUB, "medium", "mm")
    if page == 1 and enabled and not upload_enabled:
        status = "Upload vypnutý"
    if not good:
        readable(draw, status or "Zatiaľ bez úspešného merania", 253, 178, 390, 14, M_TXT_SUB, "mm")
    if last:
        when = time.strftime("%d. %m. %H:%M", time.localtime(last.at))
        info = status or ("Posledný test" if getattr(last, field) is not None else "Bez výsledku")
        draw_text(draw, (15, 272), f"{info}  {when}", 11, M_TXT_SUB, "medium", "lm")
    elif status:
        draw_text(draw, (15, 272), status, 11, M_AMBER, "medium", "lm")
    draw_text(draw, (465, 272), f"Úspešné merania  {len(good)} / {len(data)}", 11, M_TXT_SUB, "medium", "rm")
    draw_modern_dock(canvas, VIEW_INTERNET, auto, hits, f"{period}  ›", "internet_range", M_ACCENT)


def network_details(canvas, draw, stats, status, last):
    def unit(v, suffix):
        return "—" if v is None else f"{v:.1f} {suffix}".replace(".", ",")

    def duration(v):
        return "—" if v is None else f"{v // 3600} h {v // 60 % 60} min {v % 60} s"

    draw_text(
        draw,
        (15, 68),
        stats.get("status", status or "Čakám na kontrolu…"),
        17,
        M_MINT if stats.get("online") else M_AMBER,
        "semibold",
        "lm",
    )
    draw_text(draw, (463, 68), "Posledných 24 h", 12, M_TXT_SUB, "medium", "rm")
    for i, (label, key, suffix) in enumerate(
        [("Ping", "ping", "ms"), ("Jitter", "jitter", "ms"), ("Strata paketov", "loss", "%")]
    ):
        x = 12 + 154 * i
        draw_glass_surface(canvas, (x, 90, x + 147, 157), radius=14, fill=(*M_ACCENT, 24), shadow=False)
        draw_text(draw, (x + 74, 108), label, 12, M_TXT_SUB, "medium", "mm")
        draw_text(draw, (x + 74, 135), unit(stats.get(key), suffix), 20, M_ACCENT, "bold", "mm")
    for i, (label, value) in enumerate(
        [
            ("Dostupnosť", unit(stats.get("uptime"), "%")),
            ("Výpadky", str(stats.get("outages", "—"))),
            ("Bez spojenia", duration(stats.get("down"))),
            ("Sledované", duration(stats.get("observed"))),
            ("Prvé dáta", unit(last.ttfb if last else None, "ms")),
            ("Kontrola", time.strftime("%H:%M:%S", time.localtime(stats["at"])) if stats else "—"),
        ]
    ):
        x, y = 15 + 232 * (i % 2), 182 + i // 2 * 36
        draw_text(draw, (x, y), label, 12, M_TXT_SUB, "medium", "lm")
        draw_text(draw, (x + 216, y), value, 14, M_TXT, "semibold", "rm")
