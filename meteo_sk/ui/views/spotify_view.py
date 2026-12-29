"""View 4: Modern Spotify Now Playing with dynamic album-art ambient glow & frosted controls."""

from __future__ import annotations

import time

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from ...constants import VIEW_SPOTIFY
from ...state import AppState
from ..theme import (
    HitZone,
    M_ACCENT,
    M_AMBER,
    M_SPT,
    M_TXT,
    M_TXT_MUTED,
    M_TXT_SUB,
    draw_aa_circle,
    draw_glass_surface,
    draw_modern_dock,
    draw_spotify_logo,
    draw_text,
    draw_translucent_pill,
    make_ambient_bg,
    slice_marquee,
)


def _extract_dominant_color(img: Image.Image) -> tuple[int, int, int]:
    tiny = img.resize((12, 12), Image.Resampling.BILINEAR).convert("RGB")
    best = (30, 185, 84)
    best_score = -1.0
    for r, g, b in tiny.getdata():
        mx, mn = max(r, g, b), min(r, g, b)
        sat = (mx - mn) / max(1, mx)
        score = sat * (mx / 255.0)
        if mx > 50 and score > best_score:
            best_score = score
            best = (r, g, b)
    return best


def _rounded_cover_with_shadow(canvas: Image.Image, cover: Image.Image, x: int, y: int, size: int = 152, radius: int = 18) -> None:
    # Soft drop shadow
    pad = 12
    sh = Image.new("RGBA", (size + 2 * pad, size + 2 * pad), (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle((pad, pad + 4, pad + size, pad + size + 4), radius=radius, fill=(0, 0, 0, 120))
    sh = sh.filter(ImageFilter.GaussianBlur(radius=6))
    canvas.alpha_composite(sh, (x - pad, y - pad))

    # 2x AA rounded album art
    sq = ImageOps.fit(cover.convert("RGBA"), (size, size), method=Image.Resampling.LANCZOS)
    s = 2
    mask_hi = Image.new("L", (size * s, size * s), 0)
    ImageDraw.Draw(mask_hi).rounded_rectangle((0, 0, size * s - 1, size * s - 1), radius=radius * s, fill=255)
    sq.putalpha(mask_hi.resize((size, size), Image.Resampling.LANCZOS))
    canvas.alpha_composite(sq, (x, y))

    # Subtle specular rim
    draw_glass_surface(canvas, (x, y, x + size, y + size), radius=radius, fill=(0, 0, 0, 0), border=(255, 255, 255, 42), shadow=False)


def _draw_aa_transport(canvas: Image.Image, cx: int, cy: int, kind: str, color: tuple[int, int, int]) -> None:
    s = 2
    sz = 36
    hi = Image.new("RGBA", (sz * s, sz * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(hi)
    c = sz * s // 2
    col = (*color, 255)
    if kind == "play":
        d.polygon([(c - 10, c - 18), (c - 10, c + 18), (c + 18, c)], fill=col)
    elif kind == "pause":
        d.rounded_rectangle((c - 15, c - 17, c - 4, c + 17), radius=4, fill=col)
        d.rounded_rectangle((c + 4, c - 17, c + 15, c + 17), radius=4, fill=col)
    elif kind == "next":
        d.polygon([(c - 14, c - 13), (c - 14, c + 13), (c + 6, c)], fill=col)
        d.rounded_rectangle((c + 8, c - 13, c + 14, c + 13), radius=2, fill=col)
    elif kind == "prev":
        d.rounded_rectangle((c - 14, c - 13, c - 8, c + 13), radius=2, fill=col)
        d.polygon([(c + 14, c - 13), (c + 14, c + 13), (c - 6, c)], fill=col)
    canvas.alpha_composite(hi.resize((sz, sz), Image.Resampling.LANCZOS), (cx - sz // 2, cy - sz // 2))


def render_spotify(canvas: Image.Image, state: AppState, hits: list[HitZone]) -> None:
    now = time.monotonic()
    with state.lock:
        sp = state.spotify
        configured = sp.configured
        active = sp.active
        playing = sp.playing
        shuffle = sp.shuffle
        volume = sp.volume
        progress_ms = sp.progress_ms
        duration_ms = sp.duration_ms
        sync_ts = sp.sync_ts
        track = sp.track
        artist = sp.artist
        device = sp.device
        status = sp.status
        pending = sp.pending_cmd
        target_vol = sp.target_vol
        target_shf = sp.target_shuffle
        cover_img = sp.cover_img.copy() if sp.cover_img is not None else None
        auto_cycle = state.auto_cycle

    # Dynamic ambient backdrop derived from cover art dominant color!
    dom = _extract_dominant_color(cover_img) if (cover_img is not None and active) else M_SPT
    bg_key = f"spt_{dom[0] // 16}_{dom[1] // 16}_{dom[2] // 16}"
    canvas.paste(
        make_ambient_bg(
            bg_key,
            base=(10, 12, 18),
            glows=(
                (110, 105, 220, dom, 105),
                (380, 210, 190, (24, 148, 72), 55),
            ),
        ),
        (0, 0),
    )

    if not configured:
        draw_glass_surface(canvas, (34, 30, 446, 256), radius=20, fill=(255, 255, 255, 14), border=(255, 255, 255, 26), tint_top=(*M_SPT, 28))
        draw_spotify_logo(canvas, 240, 88, 28, M_SPT)
        draw = ImageDraw.Draw(canvas)
        draw_text(draw, (240, 138), "Prepoj Spotify účet", size=19, color=M_TXT, weight="semibold", anchor="mm")
        draw_text(draw, (240, 168), "Spusti: python3 get_spotify_token.py", size=13, color=M_SPT, weight="semibold", anchor="mm")
        draw_text(draw, (240, 194), "Doplň client_id, client_secret a refresh_token do config.json", size=11, color=M_TXT_SUB, anchor="mm")
        draw_modern_dock(canvas, VIEW_SPOTIFY, auto_cycle, hits)
        return

    eff_playing = True if pending == "play" else (False if pending == "pause" else playing)
    eff_shuffle = target_shf if pending == "shuffle" else shuffle
    eff_vol = target_vol if pending == "volume" else volume

    cur_prog = progress_ms
    if active and eff_playing and sync_ts > 0:
        cur_prog += int(min(60.0, max(0.0, now - sync_ts)) * 1000)
    if duration_ms > 0:
        cur_prog = min(cur_prog, duration_ms)
    frac = (cur_prog / duration_ms) if (active and duration_ms > 0) else 0.0

    # Left: Floating rounded album art + device pill + shuffle pill
    if cover_img is not None and active:
        _rounded_cover_with_shadow(canvas, cover_img, 18, 18, size=150, radius=18)
    else:
        draw_glass_surface(canvas, (18, 18, 168, 168), radius=18, fill=(255, 255, 255, 14), border=(255, 255, 255, 24))
        draw_spotify_logo(canvas, 93, 93, 42, M_SPT if active else (58, 86, 68))

    # Device glass pill
    draw_glass_surface(canvas, (18, 180, 168, 214), radius=12, fill=(255, 255, 255, 14), border=(255, 255, 255, 22), shadow=False)
    draw_spotify_logo(canvas, 34, 197, 8, M_SPT if active else M_TXT_MUTED)

    # Shuffle glass pill
    shf_fill = (*M_SPT, 42) if eff_shuffle else (255, 255, 255, 12)
    shf_bord = (*M_SPT, 110) if eff_shuffle else (255, 255, 255, 22)
    draw_glass_surface(canvas, (18, 222, 168, 264), radius=13, fill=shf_fill, border=shf_bord, shadow=False)
    hits.append(HitZone(18, 222, 168, 264, "spotify_shuffle"))

    # Right side (x=186..464): Clean typography, progress, glowing circular buttons, sleek volume
    rx0, rx1 = 186, 464

    # Transport buttons (soft frosted glass + glowing green hero Play/Pause)
    t_cy = 166
    prev_cx, play_cx, next_cx = 238, 325, 412

    draw_aa_circle(canvas, prev_cx, t_cy, 24, fill=(255, 255, 255, 18), outline=(255, 255, 255, 32))
    _draw_aa_transport(canvas, prev_cx, t_cy, "prev", M_AMBER if pending == "prev" else M_TXT)
    hits.append(HitZone(prev_cx - 28, t_cy - 28, prev_cx + 28, t_cy + 28, "spotify_prev"))

    hero_fill = (*M_SPT, 250) if active else (255, 255, 255, 32)
    hero_glow = (*M_SPT, 95) if (active and eff_playing) else None
    draw_aa_circle(canvas, play_cx, t_cy, 31, fill=hero_fill, outline=(*M_AMBER, 220) if pending in ("play", "pause") else None, outline_w=2, glow=hero_glow)
    _draw_aa_transport(canvas, play_cx, t_cy, "pause" if eff_playing else "play", (10, 14, 18) if active else M_TXT)
    hits.append(HitZone(play_cx - 35, t_cy - 35, play_cx + 35, t_cy + 35, "spotify_toggle"))

    draw_aa_circle(canvas, next_cx, t_cy, 24, fill=(255, 255, 255, 18), outline=(255, 255, 255, 32))
    _draw_aa_transport(canvas, next_cx, t_cy, "next", M_AMBER if pending == "next" else M_TXT)
    hits.append(HitZone(next_cx - 28, t_cy - 28, next_cx + 28, t_cy + 28, "spotify_next"))

    # Volume controls frosted pill container
    draw_glass_surface(canvas, (rx0, 220, rx1, 266), radius=15, fill=(255, 255, 255, 13), border=(255, 255, 255, 22), shadow=False)
    hits.append(HitZone(rx0, 218, rx0 + 44, 268, "spotify_vol_delta", -10))
    hits.append(HitZone(rx1 - 44, 218, rx1, 268, "spotify_vol_delta", 10))
    sx0, sx1 = rx0 + 48, rx1 - 48
    hits.append(HitZone(sx0 - 4, 218, sx1 + 4, 268, "spotify_vol_slider", (sx0, sx1)))

    draw = ImageDraw.Draw(canvas)
    # Device & Shuffle text
    draw_text(draw, (48, 197), (device or "Spotify")[:15], size=11, color=M_TXT if active else M_TXT_MUTED, weight="medium", anchor="lm")
    draw_text(draw, (93, 243), "Shuffle zapnuté" if eff_shuffle else "Shuffle vypnuté", size=11, color=M_SPT if eff_shuffle else M_TXT_SUB, weight="semibold", anchor="mm")

    # Track & Artist (borderless clean typography!)
    if active and track:
        draw_text(draw, (rx0, 24), slice_marquee(track, 19, now), size=22, color=M_TXT, weight="bold")
        draw_text(draw, (rx0, 54), slice_marquee(artist or "Spotify", 28, now), size=14, color=M_TXT_SUB, weight="medium")
    else:
        draw_text(draw, (rx0, 28), status or "Spotify nehrá", size=18, color=M_AMBER, weight="semibold")
        draw_text(draw, (rx0, 56), "Spusti hudbu v Spotify aplikácii", size=12, color=M_TXT_MUTED)

    # Subtle animated equalizer on top right
    eq_pat = ((4, 12, 7, 14, 5), (10, 5, 14, 8, 12), (7, 14, 4, 11, 13), (12, 8, 11, 5, 7))
    ph = int(now / 0.18) % len(eq_pat)
    for i in range(5):
        eh = eq_pat[ph][i] if (active and eff_playing) else 3
        ex = rx1 - 30 + i * 6
        draw.rounded_rectangle((ex, 72 - eh, ex + 3, 72), radius=1, fill=(*M_SPT, 235) if (active and eff_playing) else (255, 255, 255, 35))

    # Sleek thin progress bar (true alpha blended!)
    py = 96
    draw_translucent_pill(canvas, (rx0, py, rx1, py + 5), fill=(255, 255, 255, 36), radius=3)
    if frac > 0:
        fw = max(6, int((rx1 - rx0) * frac))
        draw_translucent_pill(canvas, (rx0, py, rx0 + fw, py + 5), fill=(*M_TXT, 245), radius=3)
        draw_aa_circle(canvas, rx0 + fw, py + 2, 5, fill=(255, 255, 255, 255))

    draw = ImageDraw.Draw(canvas)
    if active and duration_ms > 0:
        cs, ts_tot = cur_prog // 1000, duration_ms // 1000
        draw_text(draw, (rx0, py + 11), f"{cs // 60}:{cs % 60:02d}", size=10, color=M_TXT_SUB, weight="medium")
        draw_text(draw, (rx1, py + 11), f"{ts_tot // 60}:{ts_tot % 60:02d}", size=10, color=M_TXT_MUTED, weight="medium", anchor="ra")
    else:
        draw_text(draw, (rx0, py + 11), "--:--", size=10, color=M_TXT_MUTED)
        draw_text(draw, (rx1, py + 11), "--:--", size=10, color=M_TXT_MUTED, anchor="ra")

    # Volume text & sleek slider (true alpha blended!)
    vy = 247
    draw_text(draw, (rx0 + 22, 243), "−", size=20, color=M_TXT_SUB, weight="medium", anchor="mm")
    draw_text(draw, (rx1 - 22, 243), "+", size=20, color=M_TXT_SUB, weight="medium", anchor="mm")
    vol_lbl = f"Hlasitosť {eff_vol}%" if eff_vol >= 0 else "Hlasitosť"
    draw_text(draw, ((sx0 + sx1) // 2, 232), vol_lbl, size=10, color=M_AMBER if pending == "volume" else M_TXT_SUB, weight="medium", anchor="mm")
    draw_translucent_pill(canvas, (sx0, vy, sx1, vy + 6), fill=(255, 255, 255, 34), radius=3)
    if eff_vol > 0:
        vw = max(8, int((sx1 - sx0) * eff_vol / 100.0))
        draw_translucent_pill(canvas, (sx0, vy, sx0 + vw, vy + 6), fill=(*(M_AMBER if pending == "volume" else M_SPT), 240), radius=3)
        draw_aa_circle(canvas, sx0 + vw, vy + 3, 6, fill=(255, 255, 255, 255))

    draw_modern_dock(canvas, VIEW_SPOTIFY, auto_cycle, hits, ctx_label="Shuffle", ctx_action="spotify_shuffle", ctx_color=M_SPT if eff_shuffle else M_TXT_SUB)
