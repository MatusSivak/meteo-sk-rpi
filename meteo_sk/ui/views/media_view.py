"""Film and series charts with touch tabs and five titles per page."""

import time

from PIL import Image, ImageDraw

from ...constants import VIEW_MEDIA
from ...state import AppState
from ..theme import (
    FONTS,
    HitZone,
    M_ACCENT,
    M_AMBER,
    M_MINT,
    M_PURPLE,
    M_TXT,
    M_TXT_SUB,
    draw_glass_surface,
    draw_modern_dock,
    draw_text,
    make_ambient_bg,
)


def _title(draw, name, y):
    for size in (16, 15, 14, 13):
        font = FONTS.get(size, "semibold")
        if font.getlength(name) <= 327:
            draw_text(draw, (55, y), name, size, M_TXT, "semibold", "lm")
            return
    split = min(len(name), 58)
    while split > 1 and font.getlength(name[:split]) > 327:
        split -= 1
    split = name.rfind(" ", 1, split + 1) if " " in name[1 : split + 1] else split
    draw_text(draw, (55, y - 8), name[:split], size, M_TXT, "semibold", "lm")
    rest = name[split:].strip()
    if font.getlength(rest) > 327:
        rest = rest[:58]
        while rest and font.getlength(rest + "…") > 327:
            rest = rest[:-1]
        rest += "…"
    draw_text(draw, (55, y + 8), rest, size, M_TXT, "semibold", "lm")


def render_media(canvas: Image.Image, state: AppState, hits: list[HitZone]) -> None:
    with state.lock:
        tab = state.media_tab
        titles = state.media[tab]
        page = state.media_page if len(titles) > 5 else 0
        updated, status = state.media_updated, state.media_status
        auto = state.auto_cycle
        previous = state.previous_chart

    accent = M_MINT if tab else M_PURPLE
    canvas.paste(
        make_ambient_bg(
            "media",
            base=(9, 14, 27),
            glows=(
                (45, 50, 225, (88, 52, 140), 98),
                (435, 215, 260, (21, 86, 108), 75),
            ),
        ),
        (0, 0),
    )
    if state.detail_request:
        return detail(canvas, state, hits)
    draw = ImageDraw.Draw(canvas)
    draw_glass_surface(canvas, (12, 8, 226, 47), radius=13, fill=(255, 255, 255, 14), shadow=False)
    for i, label in enumerate(("Filmy", "Seriály")):
        x = 15 + i * 105
        if tab == i:
            draw_glass_surface(
                canvas,
                (x, 11, x + 102, 44),
                radius=11,
                fill=(*accent, 56),
                border=(*accent, 105),
                shadow=False,
            )
        draw_text(draw, (x + 51, 27), label, 15, M_TXT if tab == i else M_TXT_SUB, "semibold", "mm")
        hits.append(HitZone(x - 2, 0, x + 102, 52, "media_tab", i))
    draw_text(draw, (295, 27), "TOP 48 h", 17, accent, "bold", "mm")
    if len(titles) > 5:
        draw_glass_surface(canvas, (365, 8, 468, 47), radius=13, fill=(*M_ACCENT, 30), shadow=False)
        draw_text(draw, (417, 27), f"{page + 1} / 2    ›", 15, M_TXT, "semibold", "mm")
        hits.append(HitZone(359, 0, 479, 52, "media_page"))

    if not titles:
        draw_text(draw, (240, 150), status or "Žiadne tituly v tejto kategórii", 16, M_TXT, "semibold", "mm")
    for row, item in enumerate(titles[page * 5 : page * 5 + 5]):
        y = 76 + row * 41
        rank = page * 5 + row + 1
        if row:
            draw.line((16, y - 21, 463, y - 21), fill=(53, 59, 80))
        draw_text(
            draw,
            (29, y - 4 if previous else y),
            f"{rank:02d}",
            16,
            M_AMBER if rank == 1 else accent,
            "bold",
            "mm",
        )
        hits.append(HitZone(12, y - 19, 468, y + 19, "detail", (item, bool(tab))))
        if previous and previous[tab]:
            try:
                diff = previous[tab].index(item.title.casefold()) + 1 - rank
                trend = f"↑{diff}" if diff > 0 else (f"↓{-diff}" if diff else "–")
            except ValueError:
                trend = "NOVÉ"
            draw_text(
                draw, (29, y + 11), trend, 9, M_MINT if not trend.startswith("↓") else M_AMBER, "bold", "mm"
            )
        _title(draw, item.title, y)
        draw_text(draw, (462, y), item.detail, 13, M_TXT_SUB, "medium", "rm")

    draw_text(draw, (16, 272), "The Pirate Bay  •  Video", 11, M_TXT_SUB, "medium", "lm")
    if updated:
        info = (status or "Aktualizované") + time.strftime("  %H:%M", time.localtime(updated))
        draw_text(draw, (464, 272), info, 11, M_AMBER if status else M_TXT_SUB, "medium", "rm")
    draw_modern_dock(canvas, VIEW_MEDIA, auto, hits, "Obnoviť", "media_refresh", accent)


def _lines(text, size, width, max_lines, weight="medium"):
    font = FONTS.get(size, weight)
    lines = [""]
    for word in text.split():
        trial = (lines[-1] + " " + word).strip()
        if font.getlength(trial) <= width:
            lines[-1] = trial
        elif len(lines) < max_lines:
            lines.append(word)
        else:
            lines[-1] += "…"
            break
    for i, line in enumerate(lines):
        if font.getlength(line) > width:
            while line and font.getlength(line + "…") > width:
                line = line[:-1]
            lines[i] = line + "…"
    return lines


def detail(canvas, state, hits):
    with state.lock:
        item, series = state.detail_request
        obj, qr, auto = state.detail_data, state.detail_page, state.auto_cycle
    d = ImageDraw.Draw(canvas)
    draw_glass_surface(canvas, (12, 6, 104, 41), radius=11, fill=(*M_PURPLE, 43), shadow=False)
    draw_text(d, (57, 23), "‹  Späť", 14, M_TXT, "semibold", "mm")
    hits.append(HitZone(0, 0, 119, 47, "detail_back"))
    if not obj or "error" in obj:
        draw_text(d, (240, 124), _lines(item.title, 17, 430, 1)[0], 17, M_TXT, "medium", "mm")
        draw_text(d, (240, 157), obj["error"] if obj else "Načítavam detail…", 14, M_AMBER, "medium", "mm")
    elif qr and obj["qr"]:
        img = obj["qr"]
        canvas.paste(img, ((480 - img.width) // 2, 40))
        draw_text(d, (240, 273), "Naskenuj pre trailer na YouTube", 13, M_TXT, "medium", "mm")
        hits.append(HitZone(120, 45, 359, 280, "trailer"))
    else:
        source = "TMDB  •  JustWatch" if obj["source"] == "TMDB" else "Cinemeta  •  IMDb"
        draw_text(d, (462, 23), source, 12, M_TXT_SUB, "medium", "rm")
        if obj["cover"]:
            canvas.paste(obj["cover"], (14, 51))
        else:
            draw_glass_surface(canvas, (14, 51, 144, 246), radius=14, fill=(*M_PURPLE, 32), shadow=False)
            draw_text(d, (79, 151), "Seriál" if series else "Film", 18, M_TXT_SUB, "semibold", "mm")
        for i, line in enumerate(_lines(obj["title"], 19, 305, 2, "bold")):
            draw_text(d, (158, 59 + 22 * i), line, 19, M_TXT, "bold", "lm")
        label = "  •  ".join(v for v in [obj["year"], obj["runtime"], item.detail if series else ""] if v)
        draw_text(d, (158, 105), label, 13, M_MINT, "semibold", "lm")
        draw_text(
            d, (158, 125), _lines(", ".join(obj["genres"]), 12, 305, 1)[0], 12, M_TXT_SUB, "medium", "lm"
        )
        for i, line in enumerate(_lines(obj["desc"] or "Popis nie je dostupný.", 13, 306, 6)):
            draw_text(d, (158, 150 + 17 * i), line, 13, M_TXT, "medium", "lm")
        rating = obj["rating"]
        draw_text(d, (79, 264), rating + " / 10" if rating else "Bez hodnotenia", 14, M_AMBER, "bold", "mm")
        platforms = ", ".join(obj["providers"]) or "Bez údajov o predplatnom"
        draw_text(d, (158, 264), _lines("SK  •  " + platforms, 12, 307, 1)[0], 12, M_MINT, "medium", "lm")
    has_qr = obj and obj.get("qr")
    draw_modern_dock(
        canvas,
        VIEW_MEDIA,
        auto,
        hits,
        ("Detail" if qr else "Trailer QR") if has_qr else "Späť",
        "trailer" if has_qr else "detail_back",
        M_PURPLE,
    )
