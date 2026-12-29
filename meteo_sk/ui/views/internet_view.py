"""Internet download history. Missing and failed tests break the line."""
import math
import time

from PIL import Image, ImageDraw

from ...constants import VIEW_INTERNET
from ...state import AppState
from ..theme import (
    HitZone, M_ACCENT, M_AMBER, M_CORAL, M_MINT, M_TXT, M_TXT_SUB,
    draw_glass_surface, draw_modern_dock, draw_text, make_ambient_bg,
)


def speed(value):
    return "—" if value is None else f"{value:.1f}".replace(".", ",")


def render_internet(canvas: Image.Image, state: AppState, hits: list[HitZone]) -> None:
    with state.lock:
        hours = state.internet_hours
        interval = state.internet_interval
        samples = state.speed_samples
        status = state.internet_status
        busy = state.measuring
        enabled = state.internet_enabled
        auto = state.auto_cycle

    now = time.time()
    start = now - hours * 3600
    data = [s for s in samples if start <= s.at <= now]
    good = [s.mbps for s in data if s.mbps is not None]
    last = samples[-1] if samples else None
    canvas.paste(make_ambient_bg("speed", base=(8, 15, 27), glows=(
        (60, 75, 220, (22, 107, 111), 92), (430, 200, 200, (33, 75, 156), 66),
    )), (0, 0))
    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (15, 23), "Internet", 21, M_TXT, "display_semibold", "lm")
    info = status or f"Interval {interval // 60} min"
    draw_text(draw, (355, 23), info, 12, M_AMBER if status else M_TXT_SUB, "medium", "rm")
    if enabled:
        draw_glass_surface(canvas, (369, 6, 468, 41), radius=13, fill=(*M_MINT, 30), border=(*M_MINT, 95), shadow=False)
        draw_text(draw, (418, 23), "Meriam…" if busy else "Zmerať", 14, M_MINT, "semibold", "mm")
        if not busy:
            hits.append(HitZone(362, 0, 479, 46, "internet_test"))

    draw_glass_surface(canvas, (12, 49, 468, 122), radius=15, fill=(255, 255, 255, 12), shadow=False)
    for x, label, value, unit, color in (
        (26, "Sťahovanie", speed(last.mbps if last else None), "Mb/s", M_MINT),
        (189, f"Priemer za {hours} h", speed(sum(good) / len(good) if good else None), "Mb/s", M_TXT),
        (337, "Prvé dáta", str(last.ttfb) if last and last.ttfb is not None else "—", "ms", M_ACCENT),
    ):
        draw_text(draw, (x, 68), label, 13, M_TXT_SUB, "medium", "lm")
        draw_text(draw, (x, 97), value, 25, color, "display_semibold", "lm")
        draw_text(draw, (x + 80, 100), unit, 12, M_TXT_SUB, "medium", "lm")

    left, right, top, bottom = 49, 460, 147, 239
    maximum = max(good, default=10)
    step = 10 ** math.floor(math.log10(max(maximum, 1)))
    ceiling = math.ceil(max(maximum, 1) / step) * step
    for i in range(3):
        y = top + (bottom - top) * i // 2
        draw.line((left, y, right, y), fill=(51, 71, 89))
        draw_text(draw, (left - 7, y), f"{ceiling * (2-i) / 2:g}", 11, M_TXT_SUB, "medium", "rm")
    for i in range(5):
        x = left + (right - left) * i / 4
        label = time.strftime("%H:%M", time.localtime(start + i * hours * 900))
        draw_text(draw, (x, 253), label, 11, M_TXT_SUB, "medium", "mm")

    prev = None
    for s in data:
        x = round(left + (right - left) * (s.at - start) / (hours * 3600))
        if s.mbps is None:
            draw.line((x, bottom - 5, x, bottom + 1), fill=M_CORAL, width=2)
            prev = None
            continue
        y = round(bottom - (bottom - top) * s.mbps / ceiling)
        if prev and 0 <= s.at - prev[0] < 1.6 * interval:
            draw.line((prev[1], prev[2], x, y), fill=M_MINT, width=2)
        r = 3 if s is last or len(good) < 20 else 1
        draw.ellipse((x-r, y-r, x+r, y+r), fill=M_MINT)
        prev = (s.at, x, y)
    if not good:
        draw_text(draw, (253, 178), "Zatiaľ bez úspešného merania", 14, M_TXT_SUB, "medium", "mm")
    if last:
        when = time.strftime("%d. %m. %H:%M", time.localtime(last.at))
        text = "Posledný test" if last.mbps is not None else "Test zlyhal"
        draw_text(draw, (15, 272), f"{text}  {when}", 11, M_TXT_SUB if last.mbps is not None else M_CORAL, "medium", "lm")
    draw_text(draw, (465, 272), f"Úspešné merania  {len(good)} / {len(data)}", 11, M_TXT_SUB, "medium", "rm")
    draw_modern_dock(canvas, VIEW_INTERNET, auto, hits, f"{hours} h  ›", "internet_range", M_ACCENT)
