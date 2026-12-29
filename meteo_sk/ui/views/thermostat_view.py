"""Read-only room temperatures and explicitly reported heating activity."""
from PIL import Image, ImageDraw

from ...constants import VIEW_THERMOSTATS
from ...state import AppState
from ..theme import (
    FONTS, HitZone, M_ACCENT, M_AMBER, M_CORAL, M_MINT, M_ORANGE, M_TXT, M_TXT_SUB,
    draw_glass_surface, draw_modern_dock, draw_text, make_ambient_bg,
)

ROOMS_PER_PAGE = 4


def temperature(value: float | None) -> str:
    return "—" if value is None else f"{value:.1f} °C".replace(".", ",")


def render_thermostats(canvas: Image.Image, state: AppState, hits: list[HitZone]) -> None:
    with state.lock:
        rooms = state.thermostats
        status = state.thermostat_status
        auto = state.auto_cycle
        pages = max(1, (len(rooms) + ROOMS_PER_PAGE - 1) // ROOMS_PER_PAGE)
        page = state.thermostat_page % pages

    canvas.paste(make_ambient_bg("thermostats", base=(9, 15, 27), glows=(
        (32, 90, 280, (29, 86, 136), 92), (436, 210, 235, (114, 55, 24), 78),
    )), (0, 0))
    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (15, 25), "Kúrenie", 21, M_TXT, "display_semibold", "lm")
    if pages > 1:
        draw_glass_surface(canvas, (368, 6, 468, 43), radius=13, fill=(*M_ACCENT, 35), shadow=False)
        hits.append(HitZone(362, 0, 479, 47, "thermostat_page"))
        draw_text(draw, (418, 24), f"{page + 1} / {pages}    ›", 15, M_ACCENT, "bold", "mm")
    if not rooms:
        draw_text(draw, (240, 126), status, 17, M_AMBER, "semibold", "mm")
        draw_text(draw, (240, 161), "Pridaj termostaty do aplikácie Smart Life.", 14, M_TXT, "medium", "mm")
        draw_text(draw, (240, 186), "Potom nastav miestnosti podľa návodu v projekte.", 13, M_TXT_SUB, "medium", "mm")
    else:
        draw_text(draw, (349 if pages > 1 else 463, 25), status, 13, M_TXT_SUB, "medium", "rm")
    start = page * ROOMS_PER_PAGE
    for i, room in enumerate(rooms[start:start + ROOMS_PER_PAGE]):
        x, y = 12 + i % 2 * 232, 50 + i // 2 * 116
        label, color = {
            "heating": ("Kúri", M_ORANGE), "idle": ("Nekúri", M_MINT),
            "off": ("Vypnuté", M_TXT_SUB), "cooling": ("Chladí", M_ACCENT),
        }.get(room.action, ("", M_TXT_SUB))
        if room.error:
            label, color = room.error, M_CORAL
        draw_glass_surface(canvas, (x, y, x + 224, y + 107), radius=16,
                           fill=(*color, 20), border=(*color, 60), shadow=False)
        name = " ".join(room.name.split())[:64]
        font = FONTS.get(15, "semibold")
        if font.getlength(name) > 194:
            while font.getlength(name + "…") > 194:
                name = name[:-1]
            name += "…"
        draw_text(draw, (x + 14, y + 20), name, 15, M_TXT, "semibold", "lm")
        draw_text(draw, (x + 13, y + 54), temperature(room.current), 31, M_TXT, "display_semibold", "lm")
        if room.action == "heating" and not room.error:
            for dx in (0, 8, 16):
                a, b = x + 182 + dx, y + 54
                draw.line([(a, b + 10), (a + 2, b + 5), (a - 1, b - 3), (a + 1, b - 9)], fill=color, width=3)
        if room.target is not None:
            draw_text(draw, (x + 14, y + 87), "Cieľ  " + temperature(room.target), 13, M_TXT_SUB, "medium", "lm")
        draw_text(draw, (x + 210, y + 87), label, 13, color, "semibold", "rm")
    draw_modern_dock(canvas, VIEW_THERMOSTATS, auto, hits, "Obnoviť", "thermostat_refresh", M_ORANGE)
