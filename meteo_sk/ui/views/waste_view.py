"""View 5: Modern Waste Collection Reminder & Schedule (Hamuliakovo)."""

from __future__ import annotations

import datetime

from PIL import Image, ImageDraw

from ...constants import VIEW_WASTE, WASTE_KINDS, weekday_sk
from ...state import AppState
from ...services.waste import yard_hours
from ..theme import (
    HitZone,
    M_ACCENT,
    M_AMBER,
    M_CORAL,
    M_MINT,
    M_TXT,
    M_TXT_MUTED,
    M_TXT_SUB,
    draw_bin_icon,
    draw_glass_surface,
    draw_modern_dock,
    draw_text,
    draw_translucent_line,
    make_ambient_bg,
)


def _draw_yard(canvas: Image.Image) -> None:
    hours = yard_hours()
    draw_glass_surface(canvas, (14, 213, 466, 274), radius=13,
                       fill=(255, 255, 255, 14), border=(*M_MINT, 55), shadow=False)
    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (26, 220), "Zberný dvor • Hamuliakovo", size=13, color=M_TXT,
              weight="semibold")
    draw_text(draw, (454, 226), hours["season"] + " režim", size=11,
              color=M_MINT, weight="medium", anchor="rm")
    draw_text(draw, (26, 245), hours["days"], size=12, color=M_TXT_SUB, anchor="lm")
    draw_text(draw, (454, 245), hours["morning"] + "   ·   " + hours["afternoon"],
              size=14, color=M_MINT, weight="semibold", anchor="rm")
    draw_text(draw, (26, 263), "Bežné hodiny · Výnimky: obechamuliakovo.sk",
              size=10, color=M_TXT_MUTED, anchor="lm")


def render_waste(canvas: Image.Image, state: AppState, hits: list[HitZone]) -> None:
    today_num = (datetime.date.today() - datetime.date(1970, 1, 1)).days
    with state.lock:
        wd = state.waste
        events = list(wd.events)
        live_synced = wd.live_synced
        zko_28d = wd.zko_28d
        place = state.place_name
        auto_cycle = state.auto_cycle

    hero_col = WASTE_KINDS.get(events[0].kind, WASTE_KINDS[0])[2] if events else M_ACCENT
    canvas.paste(
        make_ambient_bg(
            f"waste_{events[0].kind if events else 0}",
            base=(10, 14, 24),
            glows=(
                (115, 140, 200, hero_col, 68),
                (385, 80, 170, (44, 96, 168), 50),
            ),
        ),
        (0, 0),
    )

    # Top-right 14d/28d soft pill
    draw_glass_surface(canvas, (358, 12, 466, 42), radius=13, fill=(*M_ACCENT, 28), border=(*M_ACCENT, 72), shadow=False)
    hits.append(HitZone(358, 12, 466, 42, "waste_toggle_zko"))

    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (16, 12), "Odvoz odpadu", size=16, color=M_TXT, weight="semibold")
    sync_txt = f"{place}  •  " + ("Live iCal" if live_synced else "Harmonogram")
    draw_text(draw, (16, 33), sync_txt, size=11, color=M_MINT if live_synced else M_TXT_SUB, weight="medium")
    draw_text(draw, (412, 27), "ZKO • 28 dní" if zko_28d else "ZKO • 14 dní", size=11, color=M_ACCENT, weight="semibold", anchor="mm")

    if not events:
        draw_glass_surface(canvas, (14, 54, 466, 206), radius=18)
        draw = ImageDraw.Draw(canvas)
        draw_text(draw, (240, 130), "Načítavam kalendár odvozu odpadu...", size=14, color=M_TXT, weight="medium", anchor="mm")
        _draw_yard(canvas)
        draw_modern_dock(canvas, VIEW_WASTE, auto_cycle, hits, ctx_label="14/28d", ctx_action="waste_toggle_zko", ctx_color=M_ACCENT)
        return

    # Left Hero Frosted Card
    e0 = events[0]
    diff = max(0, e0.day_num - today_num)
    w_name, _, w_col, _ = WASTE_KINDS.get(e0.kind, WASTE_KINDS[0])

    draw_glass_surface(
        canvas, (14, 54, 214, 206), radius=18,
        fill=(255, 255, 255, 16), border=(*w_col, 85),
        tint_top=(*w_col, 42),
    )
    draw_bin_icon(canvas, 114, 88, e0.kind, size=48)

    # Right Unified Frosted Timeline Card
    draw_glass_surface(canvas, (224, 54, 466, 206), radius=18, fill=(255, 255, 255, 13), border=(255, 255, 255, 22))

    upcoming = [e for e in events[1:] if e.day_num >= today_num][:5]
    row_h = 29
    for idx, ev in enumerate(upcoming):
        y0 = 58 + idx * row_h
        cy = y0 + row_h // 2
        if idx > 0:
            draw_translucent_line(canvas, (238, y0, 452, y0), fill=(255, 255, 255, 20), width=1)
        draw_bin_icon(canvas, 246, cy, ev.kind, size=21)

    draw = ImageDraw.Draw(canvas)
    if diff == 0:
        cd_txt, cd_col = "Dnes!", M_CORAL
    elif diff == 1:
        cd_txt, cd_col = "Zajtra!", M_AMBER
    else:
        word = "dni" if 2 <= diff <= 4 else "dní"
        cd_txt, cd_col = f"Za {diff} {word}", M_TXT

    draw_text(draw, (114, 130), cd_txt, size=24, color=cd_col, weight="display_semibold", anchor="mm")
    draw_text(draw, (114, 153), w_name, size=14, color=w_col, weight="semibold", anchor="mm")
    draw_text(draw, (114, 171), f"{weekday_sk(e0.py_wday, full=True)} {e0.day:02d}.{e0.month:02d}.", size=12, color=M_TXT_SUB, weight="medium", anchor="mm")
    tip = "Vylož nádobu do 05:00" if diff == 0 else "Vylož večer vopred"
    draw_text(draw, (114, 190), tip, size=11, color=M_AMBER if diff <= 1 else M_TXT_MUTED, weight="medium", anchor="mm")

    for idx, ev in enumerate(upcoming):
        y0 = 58 + idx * row_h
        cy = y0 + row_h // 2
        d2 = max(0, ev.day_num - today_num)
        wn, _, wc, _ = WASTE_KINDS.get(ev.kind, WASTE_KINDS[0])
        draw_text(draw, (266, cy - 6), wn, size=11, color=M_TXT, weight="semibold", anchor="lm")
        draw_text(draw, (266, cy + 7), f"{weekday_sk(ev.py_wday)} {ev.day:02d}.{ev.month:02d}.{ev.year}", size=10, color=M_TXT_MUTED, anchor="lm")
        badge = "Dnes" if d2 == 0 else ("Zajtra" if d2 == 1 else f"+{d2}d")
        draw_text(draw, (452, cy), badge, size=12, color=M_AMBER if d2 <= 1 else wc, weight="semibold", anchor="rm")

    _draw_yard(canvas)
    draw_modern_dock(canvas, VIEW_WASTE, auto_cycle, hits, ctx_label="28 dní" if zko_28d else "14 dní", ctx_action="waste_toggle_zko", ctx_color=M_ACCENT)
