"""View 3: Modern Apple HomeKit / Google Home-inspired Tapo Smart Plugs Grid."""

from __future__ import annotations

from PIL import Image, ImageDraw

from ...constants import SCREEN_W, VIEW_TAPO
from ...state import AppState
from ..theme import (
    HitZone,
    M_ACCENT,
    M_AMBER,
    M_CORAL,
    M_MINT,
    M_SUN,
    M_TXT,
    M_TXT_MUTED,
    M_TXT_SUB,
    draw_aa_circle,
    draw_glass_surface,
    draw_ios_switch,
    draw_modern_dock,
    draw_power_icon,
    draw_text,
    make_ambient_bg,
)


def render_tapo(canvas: Image.Image, state: AppState, hits: list[HitZone]) -> None:
    with state.lock:
        tp = state.tapo
        plugs = list(tp.plugs)
        auth_ready = tp.auth_ready
        scanning = tp.scanning
        status = tp.status
        auto_cycle = state.auto_cycle

    on_cnt = sum(1 for p in plugs if (p.target_on if p.pending_cmd else p.is_on))
    any_power = any(p.has_power for p in plugs)
    total_w = sum(p.power_mw for p in plugs if p.has_power and p.is_on) / 1000.0

    canvas.paste(
        make_ambient_bg(
            "tapo_on" if on_cnt > 0 else "tapo_off",
            base=(11, 14, 22),
            glows=(
                (120, 80, 210, (32, 148, 108) if on_cnt > 0 else (38, 62, 104), 72),
                (380, 220, 180, (42, 92, 146), 46),
            ),
        ),
        (0, 0),
    )

    # Top-right soft pill button
    if plugs:
        if on_cnt > 0:
            draw_glass_surface(canvas, (348, 12, 466, 44), radius=14, fill=(*M_CORAL, 34), border=(*M_CORAL, 80), shadow=False)
            hits.append(HitZone(348, 12, 466, 44, "tapo_all_off"))
        else:
            draw_glass_surface(canvas, (348, 12, 466, 44), radius=14, fill=(255, 255, 255, 16), border=(255, 255, 255, 28), shadow=False)
            hits.append(HitZone(348, 12, 466, 44, "tapo_refresh"))

    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (16, 12), "Domácnosť  •  Tapo", size=16, color=M_TXT, weight="semibold")
    if scanning:
        sub, scol = "Hľadám zariadenia v sieti...", M_ACCENT
    elif plugs:
        sub = f"{on_cnt} z {len(plugs)} zapnutých" + (f"  •  {total_w:.0f} W" if any_power else "")
        scol = M_MINT if on_cnt > 0 else M_TXT_SUB
    else:
        sub, scol = status, M_AMBER
    draw_text(draw, (16, 33), sub, size=11, color=scol, weight="medium")

    if plugs:
        draw_text(draw, (407, 28), "Všetko vypnúť" if on_cnt > 0 else "Obnoviť stav", size=11, color=M_CORAL if on_cnt > 0 else M_TXT, weight="semibold", anchor="mm")

    if not plugs:
        draw_glass_surface(canvas, (36, 62, 444, 258), radius=20, fill=(255, 255, 255, 14), border=(255, 255, 255, 24))
        ic_c = M_ACCENT if scanning else M_AMBER
        draw_aa_circle(canvas, 240, 114, 26, fill=(*ic_c, 32), outline=(*ic_c, 85), glow=(*ic_c, 45))
        draw_power_icon(canvas, 240, 114, 13, ic_c, width=3)
        draw = ImageDraw.Draw(canvas)
        if not auth_ready:
            draw_text(draw, (240, 160), "Doplň Tapo účet v config.json", size=16, color=M_TXT, weight="semibold", anchor="mm")
            draw_text(draw, (240, 184), "V Tapo appke zapni: Kompatibilita tretích strán", size=12, color=M_TXT_SUB, anchor="mm")
            draw_text(draw, (240, 208), "Lokálny KLAP v2 protokol bez cloudu", size=11, color=M_TXT_MUTED, anchor="mm")
        elif scanning:
            draw_text(draw, (240, 162), "Skenujem lokálnu sieť...", size=16, color=M_ACCENT, weight="semibold", anchor="mm")
            draw_text(draw, (240, 188), "UDP 20002 & lokálny KLAP v2", size=12, color=M_TXT_SUB, anchor="mm")
        else:
            draw_text(draw, (240, 158), "Zásuvky nenájdené", size=16, color=M_TXT, weight="semibold", anchor="mm")
            draw_text(draw, (240, 182), "Skontroluj 3rd-Party Compatibility v Tapo appke", size=11, color=M_TXT_SUB, anchor="mm")
            draw_glass_surface(canvas, (164, 204, 316, 238), radius=14, fill=(*M_MINT, 34), border=(*M_MINT, 85), shadow=False)
            draw = ImageDraw.Draw(canvas)
            draw_text(draw, (240, 221), "Skenovať znova", size=12, color=M_MINT, weight="semibold", anchor="mm")
            hits.append(HitZone(164, 204, 316, 238, "tapo_rescan"))
        draw_modern_dock(canvas, VIEW_TAPO, auto_cycle, hits, ctx_label="Sken", ctx_action="tapo_rescan", ctx_color=M_ACCENT)
        return

    # Responsive HomeKit-style glass cards (y=56..274)
    n = len(plugs)
    cols = 1 if n == 1 else (2 if n <= 4 else (3 if n <= 6 else 4))
    rows = (n + cols - 1) // cols
    pad_x, pad_y, gap = 14, 56, 10
    tile_w = (SCREEN_W - 2 * pad_x - (cols - 1) * gap) // cols
    tile_h = (274 - pad_y - (rows - 1) * gap) // rows

    for idx, p in enumerate(plugs):
        r, c = divmod(idx, cols)
        x0 = pad_x + c * (tile_w + gap)
        y0 = pad_y + r * (tile_h + gap)
        x1, y1 = x0 + tile_w, y0 + tile_h

        show_on = p.target_on if p.pending_cmd else p.is_on
        if p.pending_cmd:
            fill, bord, tint = (*M_AMBER, 34), (*M_AMBER, 95), (*M_AMBER, 42)
            ic_c = M_AMBER
        elif not p.online:
            fill, bord, tint = (*M_CORAL, 24), (*M_CORAL, 75), None
            ic_c = M_CORAL
        elif show_on:
            fill, bord, tint = (44, 188, 128, 38), (94, 238, 174, 85), (64, 224, 158, 46)
            ic_c = M_MINT
        else:
            fill, bord, tint = (255, 255, 255, 13), (255, 255, 255, 22), None
            ic_c = M_TXT_MUTED

        draw_glass_surface(canvas, (x0, y0, x1, y1), radius=16, fill=fill, border=bord, tint_top=tint)
        hits.append(HitZone(x0, y0, x1, y1, "tapo_toggle", idx))

        # Power icon badge top-left + iOS switch top-right
        draw_aa_circle(
            canvas, x0 + 26, y0 + 26, 15,
            fill=(*ic_c, 42) if show_on else (255, 255, 255, 16),
            glow=(*ic_c, 50) if show_on else None,
        )
        draw_power_icon(canvas, x0 + 26, y0 + 26, 8, M_TXT if show_on else M_TXT_SUB, width=2)
        if cols <= 3:
            draw_ios_switch(canvas, x1 - 50, y0 + 15, show_on, accent=M_AMBER if p.pending_cmd else M_MINT, w=38, h=22)

        draw = ImageDraw.Draw(canvas)
        draw_text(draw, (x0 + 14, y1 - 40), p.name[:16], size=15 if cols <= 2 else 12, color=M_TXT, weight="semibold")
        if p.pending_cmd:
            meta, mcol = "Prepínam...", M_AMBER
        elif not p.online:
            meta, mcol = "Offline", M_CORAL
        elif p.has_power and show_on:
            meta, mcol = f"{p.power_mw / 1000.0:.0f} W  •  {p.today_wh / 1000.0:.2f} kWh dnes", M_SUN
        elif p.has_power:
            meta, mcol = f"Vypnuté  •  {p.today_wh / 1000.0:.2f} kWh", M_TXT_MUTED
        else:
            meta, mcol = ("Zapnuté" if show_on else "Vypnuté") + (f"  •  {p.model}" if p.model else ""), M_MINT if show_on else M_TXT_MUTED
        draw_text(draw, (x0 + 14, y1 - 20), meta, size=11 if cols <= 2 else 10, color=mcol, weight="medium")

    draw_modern_dock(canvas, VIEW_TAPO, auto_cycle, hits, ctx_label="Sken", ctx_action="tapo_rescan", ctx_color=M_ACCENT)
