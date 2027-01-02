"""Modern 2026 glassmorphism UI design system for 480x320 Raspberry Pi display (Inter 4.0 + 2x AA sprites)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from ..constants import (
    NAV_H,
    SCREEN_H,
    SCREEN_W,
    VIEW_COUNT,
    VIEW_HOME,
    VIEW_NAMES,
    WASTE_KINDS,
)

# Refined 2026 modern palette (softer, balanced luminance, iOS / VisionOS inspired)
M_BG         = (10, 15, 24)
M_TXT        = (246, 248, 252)
M_TXT_SUB    = (185, 197, 216)
M_TXT_MUTED  = (145, 159, 181)
M_ACCENT     = (86, 186, 255)      # Modern Apple sky blue
M_MINT       = (64, 224, 158)      # Soft mint emerald
M_TEAL       = (54, 206, 220)
M_AMBER      = (255, 196, 68)      # Warm solar gold
M_SUN        = (255, 224, 102)
M_ORANGE     = (255, 142, 62)
M_CORAL      = (255, 92, 106)
M_PURPLE     = (176, 128, 255)
M_SPT        = (30, 215, 96)       # Modern Spotify vibrant green

ASSETS_FONTS = Path(__file__).resolve().parent.parent / "assets" / "fonts"


@dataclass
class HitZone:
    x0: int
    y0: int
    x1: int
    y1: int
    action: str
    payload: Any = None

    def contains(self, x: int, y: int) -> bool:
        return self.x0 <= x <= self.x1 and self.y0 <= y <= self.y1


class FontBank:
    """Loads bundled Inter 4.0 & InterDisplay OTF fonts with full Slovak diacritics."""

    _WEIGHTS = {
        "regular": [
            ASSETS_FONTS / "Inter-Regular.otf",
            Path("/usr/share/fonts/opentype/inter/Inter-Regular.otf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        ],
        "medium": [
            ASSETS_FONTS / "Inter-Medium.otf",
            Path("/usr/share/fonts/opentype/inter/Inter-Medium.otf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        ],
        "semibold": [
            ASSETS_FONTS / "Inter-SemiBold.otf",
            Path("/usr/share/fonts/opentype/inter/Inter-SemiBold.otf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ],
        "bold": [
            ASSETS_FONTS / "Inter-Bold.otf",
            Path("/usr/share/fonts/opentype/inter/Inter-Bold.otf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
        ],
        "display_light": [
            ASSETS_FONTS / "InterDisplay-Light.otf",
            Path("/usr/share/fonts/opentype/inter/InterDisplay-Light.otf"),
            ASSETS_FONTS / "Inter-Regular.otf",
        ],
        "display_semibold": [
            ASSETS_FONTS / "InterDisplay-SemiBold.otf",
            Path("/usr/share/fonts/opentype/inter/InterDisplay-SemiBold.otf"),
            ASSETS_FONTS / "Inter-Bold.otf",
        ],
    }

    def __init__(self):
        self._paths: dict[str, str | None] = {}
        for k, candidates in self._WEIGHTS.items():
            self._paths[k] = next((str(p) for p in candidates if p.exists()), None)
        self._cache: dict[tuple[str, int], ImageFont.FreeTypeFont | ImageFont.ImageFont] = {}

    def get(self, size: int, weight: str = "regular"):
        key = (weight, size)
        if key not in self._cache:
            path = self._paths.get(weight) or self._paths.get("regular")
            if path:
                self._cache[key] = ImageFont.truetype(path, size)
            else:
                self._cache[key] = ImageFont.load_default()
        return self._cache[key]


FONTS = FontBank()
_BG_CACHE: dict[str, Image.Image] = {}
_ICON_CACHE: dict[tuple, Image.Image] = {}


def draw_text(
    draw: ImageDraw.ImageDraw,
    pos: tuple[float, float],
    text: str,
    size: int = 13,
    color: tuple[int, ...] = M_TXT,
    weight: str = "regular",
    anchor: str = "la",
) -> None:
    font = FONTS.get(size, weight=weight)
    fill = color if len(color) == 4 else (*color, 255)
    draw.text(pos, text, font=font, fill=fill, anchor=anchor)


def make_ambient_bg(
    key: str,
    base: tuple[int, int, int] = (10, 14, 24),
    glows: tuple[tuple[int, int, int, tuple[int, int, int], int], ...] = (),
) -> Image.Image:
    """Create & cache a silky smooth multi-bloom dark ambient gradient backdrop (480x320 RGBA)."""
    cached = _BG_CACHE.get(key)
    if cached is not None:
        return cached.copy()

    # Render at 1/4 resolution + heavy Gaussian blur + bicubic upscale -> buttery smooth zero-banding mesh!
    sw, sh = SCREEN_W // 4, SCREEN_H // 4
    small = Image.new("RGBA", (sw, sh), (*base, 255))
    # Subtle vertical luminance gradient
    sd = ImageDraw.Draw(small)
    for y in range(sh):
        t = y / max(1, sh - 1)
        r = max(0, min(255, int(base[0] + (1 - t) * 8 - t * 3)))
        g = max(0, min(255, int(base[1] + (1 - t) * 10 - t * 4)))
        b = max(0, min(255, int(base[2] + (1 - t) * 16 - t * 5)))
        sd.line((0, y, sw, y), fill=(r, g, b, 255))

    for gx, gy, rad, col, alpha in glows:
        ov = Image.new("RGBA", (sw, sh), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        sx, sy, sr = gx // 4, gy // 4, max(4, rad // 4)
        od.ellipse((sx - sr, sy - sr, sx + sr, sy + sr), fill=(*col, alpha))
        ov = ov.filter(ImageFilter.GaussianBlur(radius=max(6, sr // 2)))
        small = Image.alpha_composite(small, ov)

    full = small.resize((SCREEN_W, SCREEN_H), Image.Resampling.BICUBIC)
    _BG_CACHE[key] = full
    return full.copy()


def draw_glass_surface(
    canvas: Image.Image,
    rect: tuple[int, int, int, int],
    radius: int = 16,
    fill: tuple[int, int, int, int] = (255, 255, 255, 22),
    border: tuple[int, int, int, int] = (255, 255, 255, 42),
    shadow: bool = True,
    tint_top: tuple[int, int, int, int] | None = None,
) -> None:
    """Draw a smooth 2x anti-aliased frosted glass card with subtle elevation and whisper-thin specular edge."""
    x0, y0, x1, y1 = rect
    pad = 8 if shadow else 2
    w = (x1 - x0) + 2 * pad
    h = (y1 - y0) + 2 * pad
    if w <= 0 or h <= 0:
        return

    # Optional subtle drop shadow
    if shadow:
        sh_img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh_img)
        sd.rounded_rectangle((pad, pad + 3, w - pad, h - pad + 3), radius=radius, fill=(0, 0, 0, 58))
        sh_img = sh_img.filter(ImageFilter.GaussianBlur(radius=3))
        canvas.alpha_composite(sh_img, (x0 - pad, y0 - pad))

    # 2x supersampled crisp rounded glass surface
    s = 2
    hi = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hi)
    r_hi = (pad * s, pad * s, (w - pad) * s - 1, (h - pad) * s - 1)
    hd.rounded_rectangle(r_hi, radius=radius * s, fill=fill)

    if tint_top is not None:
        # Subtle top glow inside card
        glow_h = max(12, int((y1 - y0) * 0.45)) * s
        gmask = Image.new("L", (w * s, h * s), 0)
        ImageDraw.Draw(gmask).rounded_rectangle(r_hi, radius=radius * s, fill=255)
        grad = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
        gd = ImageDraw.Draw(grad)
        for dy in range(0, glow_h, 2):
            a = int(tint_top[3] * (1.0 - dy / glow_h))
            if a > 0:
                gd.line((pad * s, pad * s + dy, (w - pad) * s, pad * s + dy), fill=(*tint_top[:3], a), width=2)
        grad.putalpha(Image.composite(grad.getchannel("A"), Image.new("L", grad.size, 0), gmask))
        hi = Image.alpha_composite(hi, grad)
        hd = ImageDraw.Draw(hi)

    if border[3] > 0:
        hd.rounded_rectangle(r_hi, radius=radius * s, outline=border, width=s)

    card = hi.resize((w, h), Image.Resampling.LANCZOS)
    canvas.alpha_composite(card, (x0 - pad, y0 - pad))


def draw_aa_circle(
    canvas: Image.Image,
    cx: int,
    cy: int,
    r: int,
    fill: tuple[int, int, int, int] | None = None,
    outline: tuple[int, int, int, int] | None = None,
    outline_w: int = 1,
    glow: tuple[int, int, int, int] | None = None,
) -> None:
    """Draw a razor-sharp 2x anti-aliased circle with optional soft radial glow."""
    pad = (r // 2 + 6) if glow else 4
    sz = (r + pad) * 2
    if glow:
        g_img = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
        gd = ImageDraw.Draw(g_img)
        gd.ellipse((pad, pad, sz - pad, sz - pad), fill=glow)
        g_img = g_img.filter(ImageFilter.GaussianBlur(radius=max(3, r // 3)))
        canvas.alpha_composite(g_img, (cx - r - pad, cy - r - pad))

    s = 2
    hi = Image.new("RGBA", (sz * s, sz * s), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hi)
    box = (pad * s, pad * s, (sz - pad) * s - 1, (sz - pad) * s - 1)
    if fill:
        hd.ellipse(box, fill=fill)
    if outline:
        hd.ellipse(box, outline=outline, width=outline_w * s)
    circ = hi.resize((sz, sz), Image.Resampling.LANCZOS)
    canvas.alpha_composite(circ, (cx - r - pad, cy - r - pad))


def draw_ios_switch(canvas: Image.Image, x: int, y: int, is_on: bool, accent: tuple[int, int, int] = M_MINT, w: int = 38, h: int = 22) -> None:
    """Modern iOS/HomeKit-style smooth toggle pill."""
    s = 2
    hi = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
    hd = ImageDraw.Draw(hi)
    track_col = (*accent, 235) if is_on else (255, 255, 255, 36)
    hd.rounded_rectangle((0, 0, w * s - 1, h * s - 1), radius=h * s // 2, fill=track_col)
    knob_r = (h - 6) * s // 2
    kx = (w - h // 2) * s if is_on else (h // 2) * s
    ky = h * s // 2
    hd.ellipse((kx - knob_r, ky - knob_r, kx + knob_r, ky + knob_r), fill=(255, 255, 255, 250))
    canvas.alpha_composite(hi.resize((w, h), Image.Resampling.LANCZOS), (x, y))


def draw_gradient_bar(
    canvas: Image.Image,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    stops: list[tuple[float, tuple[int, int, int]]],
    radius: int = 4,
) -> None:
    """Render a smooth horizontal multi-stop gradient pill (Apple Weather temperature range bar)."""
    w, h = max(2, x1 - x0), max(2, y1 - y0)
    bar = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bar)
    for x in range(w):
        t = x / max(1, w - 1)
        col = _interp_stops(stops, t)
        bd.line((x, 0, x, h), fill=(*col, 255))

    # 2x AA rounded mask
    s = 2
    mask_hi = Image.new("L", (w * s, h * s), 0)
    ImageDraw.Draw(mask_hi).rounded_rectangle((0, 0, w * s - 1, h * s - 1), radius=radius * s, fill=255)
    mask = mask_hi.resize((w, h), Image.Resampling.LANCZOS)
    bar.putalpha(mask)
    canvas.alpha_composite(bar, (x0, y0))


def _interp_stops(stops: list[tuple[float, tuple[int, int, int]]], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    for i in range(1, len(stops)):
        t0, c0 = stops[i - 1]
        t1, c1 = stops[i]
        if t <= t1:
            f = (t - t0) / max(1e-6, t1 - t0)
            return (
                int(c0[0] + (c1[0] - c0[0]) * f),
                int(c0[1] + (c1[1] - c0[1]) * f),
                int(c0[2] + (c1[2] - c0[2]) * f),
            )
    return stops[-1][1]


def temp_rgb_smooth(temp_c: float) -> tuple[int, int, int]:
    """Smooth modern temperature color mapping (icy blue -> sky -> mint -> warm gold -> coral)."""
    stops = [
        (0.0, (90, 188, 255)),
        (0.28, (72, 214, 238)),
        (0.55, (72, 224, 152)),
        (0.78, (255, 202, 68)),
        (1.0, (255, 102, 92)),
    ]
    t = (temp_c + 6.0) / 38.0
    return _interp_stops(stops, t)


def alert_color(level: int) -> tuple[int, int, int]:
    if level >= 3:
        return M_CORAL
    if level == 2:
        return M_ORANGE
    if level == 1:
        return M_AMBER
    return M_TXT_MUTED


def slice_marquee(text: str, max_chars: int, now_ts: float) -> str:
    if len(text) <= max_chars:
        return text
    span = len(text) - max_chars + 4
    step = int(now_ts / 0.35) % (span + 4)
    off = max(0, min(len(text) - max_chars, step - 2))
    return text[off : off + max_chars]


def catmull_rom_points(pts: list[tuple[float, float]], samples_per_seg: int = 10) -> list[tuple[float, float]]:
    """Generate silky smooth spline curve through control points."""
    if len(pts) < 2:
        return list(pts)
    ext = [pts[0]] + list(pts) + [pts[-1]]
    out: list[tuple[float, float]] = []
    for i in range(1, len(ext) - 2):
        p0, p1, p2, p3 = ext[i - 1], ext[i], ext[i + 1], ext[i + 2]
        for s in range(samples_per_seg):
            t = s / float(samples_per_seg)
            t2, t3 = t * t, t * t * t
            x = 0.5 * ((2 * p1[0]) + (-p0[0] + p2[0]) * t + (2 * p0[0] - 5 * p1[0] + 4 * p2[0] - p3[0]) * t2 + (-p0[0] + 3 * p1[0] - 3 * p2[0] + p3[0]) * t3)
            y = 0.5 * ((2 * p1[1]) + (-p0[1] + p2[1]) * t + (2 * p0[1] - 5 * p1[1] + 4 * p2[1] - p3[1]) * t2 + (-p0[1] + 3 * p1[1] - 3 * p2[1] + p3[1]) * t3)
            out.append((x, y))
    out.append(pts[-1])
    return out


# -------------------- CACHED 2x AA MODERN VECTOR SPRITES --------------------

def draw_weather_icon(canvas: Image.Image, cx: int, cy: int, wmo: int, is_day: bool = True, size: int = 56) -> None:
    """Modern Apple Weather-inspired glowing sun & soft shaded clouds (2x AA cached sprite)."""
    key = ("wx", wmo, is_day, size)
    sprite = _ICON_CACHE.get(key)
    if sprite is None:
        s = 2
        w = size * s
        hi = Image.new("RGBA", (w, w), (0, 0, 0, 0))
        d = ImageDraw.Draw(hi)
        c = w // 2
        clear = wmo == 0
        partly = wmo in (1, 2)
        fog = wmo in (45, 48)
        rain = (51 <= wmo <= 67) or (80 <= wmo <= 82)
        snow = (71 <= wmo <= 77) or (85 <= wmo <= 86)
        storm = wmo >= 95

        if clear or partly:
            sx = c - int(w * 0.14) if partly else c
            sy = c - int(w * 0.12) if partly else c
            if is_day:
                r = int(w * (0.20 if partly else 0.25))
                # Soft solar glow halo
                glow = Image.new("RGBA", (w, w), (0, 0, 0, 0))
                ImageDraw.Draw(glow).ellipse((sx - r - 10, sy - r - 10, sx + r + 10, sy + r + 10), fill=(255, 196, 48, 120))
                glow = glow.filter(ImageFilter.GaussianBlur(radius=max(4, w // 12)))
                hi = Image.alpha_composite(hi, glow)
                d = ImageDraw.Draw(hi)
                d.ellipse((sx - r, sy - r, sx + r, sy + r), fill=(255, 186, 42, 255))
                r2 = int(r * 0.78)
                d.ellipse((sx - r2 - 2, sy - r2 - 2, sx + r2 - 2, sy + r2 - 2), fill=(255, 232, 112, 255))
            else:
                r = int(w * 0.21)
                glow = Image.new("RGBA", (w, w), (0, 0, 0, 0))
                ImageDraw.Draw(glow).ellipse((sx - r - 6, sy - r - 6, sx + r + 6, sy + r + 6), fill=(180, 210, 255, 80))
                glow = glow.filter(ImageFilter.GaussianBlur(radius=max(4, w // 14)))
                hi = Image.alpha_composite(hi, glow)
                d = ImageDraw.Draw(hi)
                moon = Image.new("RGBA", (w, w), (0, 0, 0, 0))
                md = ImageDraw.Draw(moon)
                md.ellipse((sx - r, sy - r, sx + r, sy + r), fill=(246, 236, 178, 255))
                md.ellipse((sx - r + int(r * 0.65), sy - r - int(r * 0.25), sx + r + int(r * 0.65), sy + r - int(r * 0.25)), fill=(0, 0, 0, 0))
                hi = Image.alpha_composite(hi, moon)
                d = ImageDraw.Draw(hi)

        if not clear:
            oy = c - int(w * 0.05) if (rain or snow or storm) else (c + int(w * 0.08) if partly else c + int(w * 0.02))
            base_c = (158, 174, 198, 245) if (storm or rain) else (228, 236, 248, 248)
            hi_c = (196, 210, 230, 240) if (storm or rain) else (255, 255, 255, 250)
            # Soft shadow under cloud
            r1, r2, r3 = int(w * 0.16), int(w * 0.22), int(w * 0.15)
            d.ellipse((c - int(w * 0.30), oy - r1 + 4, c - int(w * 0.30) + 2 * r1, oy + r1 + 4), fill=base_c)
            d.ellipse((c - int(w * 0.18), oy - r2 - 6, c - int(w * 0.18) + 2 * r2, oy + r2 - 6), fill=base_c)
            d.ellipse((c + int(w * 0.04), oy - r3 + 2, c + int(w * 0.04) + 2 * r3, oy + r3 + 2), fill=base_c)
            d.rounded_rectangle((c - int(w * 0.20), oy - 2, c + int(w * 0.24), oy + r1 + 4), radius=r1 // 2, fill=base_c)
            # Top soft highlight puff
            d.ellipse((c - int(w * 0.15), oy - r2 - 4, c + int(w * 0.14), oy + int(r2 * 0.3)), fill=hi_c)

        if fog:
            for idx, dy in enumerate((int(w * 0.22), int(w * 0.32))):
                hw = int(w * (0.28 - idx * 0.06))
                d.rounded_rectangle((c - hw, c + dy, c + hw, c + dy + max(4, w // 22)), radius=3, fill=(196, 210, 228, 190))

        if rain:
            for k in (-1, 0, 1):
                rx = c + int(k * w * 0.15)
                ry = c + int(w * 0.22)
                d.line((rx + 3, ry, rx - 3, ry + int(w * 0.14)), fill=(86, 196, 255, 245), width=max(3, w // 26))

        if snow:
            for k in (-1, 0, 1):
                rx = c + int(k * w * 0.15)
                ry = c + int(w * (0.28 if k == 0 else 0.23))
                rr = max(3, w // 26)
                d.ellipse((rx - rr, ry - rr, rx + rr, ry + rr), fill=(232, 244, 255, 245))

        if storm:
            pts = [
                (c + 2, c + int(w * 0.12)),
                (c - int(w * 0.09), c + int(w * 0.27)),
                (c + 2, c + int(w * 0.27)),
                (c - int(w * 0.06), c + int(w * 0.42)),
            ]
            d.line(pts, fill=(255, 222, 76, 255), width=max(4, w // 22))

        sprite = hi.resize((size, size), Image.Resampling.LANCZOS)
        _ICON_CACHE[key] = sprite

    canvas.alpha_composite(sprite, (cx - size // 2, cy - size // 2))


def draw_moon_icon(canvas: Image.Image, cx: int, cy: int, r: int, phase: float) -> None:
    """Anti-aliased realistic shaded astronomical Moon with soft lunar halo."""
    key = ("moon", r, int(round(phase * 64)))
    sprite = _ICON_CACHE.get(key)
    if sprite is None:
        pad = max(6, r // 2)
        sz = (r + pad) * 2
        s = 2
        hi_sz = sz * s
        hi_r = r * s
        hi_c = hi_sz // 2

        glow = Image.new("RGBA", (sz, sz), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse((pad, pad, sz - pad, sz - pad), fill=(255, 232, 148, 65))
        glow = glow.filter(ImageFilter.GaussianBlur(radius=max(3, r // 3)))

        hi = Image.new("RGBA", (hi_sz, hi_sz), (0, 0, 0, 0))
        px = hi.load()
        k = math.cos(phase * math.tau)
        waxing = phase < 0.5
        for dy in range(-hi_r, hi_r + 1):
            span = math.sqrt(max(0.0, float(hi_r * hi_r - dy * dy)))
            tx = k * span
            for dx in range(-hi_r, hi_r + 1):
                d2 = dx * dx + dy * dy
                if d2 > hi_r * hi_r:
                    continue
                # Soft terminator transition (4px feather in 2x space)
                dist_term = (dx - tx) if waxing else (-tx - dx)
                lit_f = max(0.0, min(1.0, (dist_term + 3.0) / 6.0))
                dark = (34, 42, 58)
                bright = (252, 234, 152)
                # Subtle maria/craters
                if ((dx + int(hi_r * 0.25)) ** 2 + (dy + int(hi_r * 0.16)) ** 2 < (hi_r * 0.22) ** 2) or (
                    (dx - int(hi_r * 0.22)) ** 2 + (dy - int(hi_r * 0.25)) ** 2 < (hi_r * 0.16) ** 2
                ):
                    bright = (228, 208, 128)
                cr = int(dark[0] + (bright[0] - dark[0]) * lit_f)
                cg = int(dark[1] + (bright[1] - dark[1]) * lit_f)
                cb = int(dark[2] + (bright[2] - dark[2]) * lit_f)
                px[hi_c + dx, hi_c + dy] = (cr, cg, cb, 255)

        disc = hi.resize((sz, sz), Image.Resampling.LANCZOS)
        sprite = Image.alpha_composite(glow, disc)
        _ICON_CACHE[key] = sprite

    sz = sprite.width
    canvas.alpha_composite(sprite, (cx - sz // 2, cy - sz // 2))


def draw_power_icon(canvas: Image.Image, cx: int, cy: int, r: int, color: tuple[int, int, int], width: int = 3) -> None:
    s = 2
    sz = (r + 5) * 2
    hi = Image.new("RGBA", (sz * s, sz * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(hi)
    c = sz * s // 2
    rr = r * s
    d.arc((c - rr, c - rr, c + rr, c + rr), start=-52, end=232, fill=(*color, 255), width=width * s)
    d.line((c, c - rr - 2, c, c + 2), fill=(*color, 255), width=width * s)
    canvas.alpha_composite(hi.resize((sz, sz), Image.Resampling.LANCZOS), (cx - sz // 2, cy - sz // 2))


def draw_bin_icon(canvas: Image.Image, cx: int, cy: int, kind: int, size: int = 56) -> None:
    """Clean modern rounded vector wheelie bin icon (2x AA cached)."""
    key = ("bin", kind, size)
    sprite = _ICON_CACHE.get(key)
    if sprite is None:
        _, _, hi_c, body_c = WASTE_KINDS.get(kind, WASTE_KINDS[0])
        s = 2
        w = size * s
        hi = Image.new("RGBA", (w, w), (0, 0, 0, 0))
        d = ImageDraw.Draw(hi)
        c = w // 2
        # Soft ambient glow behind big bins
        if size >= 44:
            glow = Image.new("RGBA", (w, w), (0, 0, 0, 0))
            ImageDraw.Draw(glow).ellipse((w * 0.2, w * 0.2, w * 0.8, w * 0.8), fill=(*hi_c, 70))
            glow = glow.filter(ImageFilter.GaussianBlur(radius=w // 9))
            hi = Image.alpha_composite(hi, glow)
            d = ImageDraw.Draw(hi)

        # Lid + handle
        d.rounded_rectangle((c - w * 0.14, w * 0.14, c + w * 0.14, w * 0.22), radius=w * 0.04, fill=(*hi_c, 255))
        d.rounded_rectangle((c - w * 0.30, w * 0.20, c + w * 0.30, w * 0.29), radius=w * 0.04, fill=(*hi_c, 255))
        # Tapered body (rounded rect)
        d.rounded_rectangle((c - w * 0.25, w * 0.31, c + w * 0.25, w * 0.80), radius=w * 0.06, fill=(*body_c, 245), outline=(*hi_c, 255), width=max(2, w // 28))
        # Minimal vertical ribs
        for off in (-0.11, 0.0, 0.11):
            rx = c + w * off
            d.rounded_rectangle((rx - w * 0.025, w * 0.41, rx + w * 0.025, w * 0.70), radius=w * 0.02, fill=(*hi_c, 220))
        # Wheels
        wr = w * 0.075
        for wx in (c - w * 0.17, c + w * 0.17):
            d.ellipse((wx - wr, w * 0.76, wx + wr, w * 0.76 + 2 * wr), fill=(52, 60, 74, 255), outline=(220, 228, 240, 220), width=max(1, w // 44))

        sprite = hi.resize((size, size), Image.Resampling.LANCZOS)
        _ICON_CACHE[key] = sprite
    canvas.alpha_composite(sprite, (cx - size // 2, cy - size // 2))


def draw_spotify_logo(canvas: Image.Image, cx: int, cy: int, r: int, color: tuple[int, int, int] = M_SPT) -> None:
    key = ("spt", r, color)
    sprite = _ICON_CACHE.get(key)
    if sprite is None:
        s = 2
        sz = (r + 2) * 2
        hi = Image.new("RGBA", (sz * s, sz * s), (0, 0, 0, 0))
        d = ImageDraw.Draw(hi)
        c = sz * s // 2
        rr = r * s
        d.ellipse((c - rr, c - rr, c + rr, c + rr), fill=(*color, 255))
        for y_fac, w_fac, th in ((-0.22, 0.56, max(3, rr // 7)), (0.08, 0.46, max(3, rr // 8)), (0.36, 0.36, max(2, rr // 9))):
            y_off = int(rr * y_fac)
            hw = int(rr * w_fac)
            pts = [(c + dx, c + y_off - int(((hw * hw - dx * dx) * 0.22) / max(1, hw)) + int(dx * 0.10)) for dx in range(-hw, hw + 1, 2)]
            if len(pts) >= 2:
                d.line(pts, fill=(10, 14, 18, 255), width=th)
        sprite = hi.resize((sz, sz), Image.Resampling.LANCZOS)
        _ICON_CACHE[key] = sprite
    sz = sprite.width
    canvas.alpha_composite(sprite, (cx - sz // 2, cy - sz // 2))


def draw_flight_jet(canvas: Image.Image, cx: int, cy: int, heading_deg: float, color: tuple[int, int, int], is_prop: bool = False, scale: float = 1.0) -> None:
    s = 2
    sz = int(28 * scale)
    hi = Image.new("RGBA", (sz * s, sz * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(hi)
    c = sz * s // 2
    rad = math.radians(heading_deg)
    vx, vy = math.sin(rad), -math.cos(rad)
    px, py = -vy, vx

    def pt(fwd: float, side: float) -> tuple[float, float]:
        return (c + (vx * fwd + px * side) * scale * s, c + (vy * fwd + py * side) * scale * s)

    # Nose extends farther than the tail, contrasting nose tip and swept wings
    # make clockwise true-north rotation unmistakable even at 20px on the Pi.
    # Dark edge prevents route lines of the same colour from merging into the icon.
    edge = (9, 18, 30, 240)
    nose = tuple(round(v * 0.20 + 255 * 0.80) for v in color)
    if is_prop:
        poly = [
            pt(12, 0), pt(6, 1.5), pt(1, 1.5), pt(0, 7),
            pt(-2, 7), pt(-2, 1.5), pt(-6, 1.0), pt(-7, 3.5),
            pt(-8, 3.5), pt(-7, 0), pt(-8, -3.5), pt(-7, -3.5),
            pt(-6, -1.0), pt(-2, -1.5), pt(-2, -7), pt(0, -7),
            pt(1, -1.5), pt(6, -1.5),
        ]
    else:
        poly = [
            pt(12, 0), pt(5, 1.8), pt(2, 1.8), pt(-3, 8),
            pt(-5, 8), pt(-3, 1.7), pt(-6, 1.1), pt(-7, 3.5),
            pt(-8, 3.5), pt(-7, 0), pt(-8, -3.5), pt(-7, -3.5),
            pt(-6, -1.1), pt(-3, -1.7), pt(-5, -8), pt(-3, -8),
            pt(2, -1.8), pt(5, -1.8),
        ]
    d.polygon(poly, fill=(*color, 255), outline=edge, width=max(1, round(scale*s*.65)))
    d.polygon([pt(11.5, 0), pt(5.5, 1.3), pt(5.5, -1.3)], fill=(*nose, 255))
    canvas.alpha_composite(hi.resize((sz, sz), Image.Resampling.LANCZOS), (cx - sz // 2, cy - sz // 2))


def draw_trend_arrow(canvas: Image.Image, cx: int, cy: int, trend: int, size: int = 18) -> None:
    s = 2
    w = size * s
    hi = Image.new("RGBA", (w, w), (0, 0, 0, 0))
    d = ImageDraw.Draw(hi)
    c = w // 2
    r = int(w * 0.32)
    if trend > 0:
        col = (*M_MINT, 255)
        d.line((c - r, c + r // 2, c + r, c - r // 2), fill=col, width=4)
        d.line((c + r - 10, c - r // 2, c + r, c - r // 2), fill=col, width=4)
        d.line((c + r, c - r // 2, c + r, c - r // 2 + 10), fill=col, width=4)
    elif trend < 0:
        col = (*M_CORAL, 255)
        d.line((c - r, c - r // 2, c + r, c + r // 2), fill=col, width=4)
        d.line((c + r - 10, c + r // 2, c + r, c + r // 2), fill=col, width=4)
        d.line((c + r, c + r // 2, c + r, c + r // 2 - 10), fill=col, width=4)
    else:
        col = (*M_AMBER, 255)
        d.line((c - r, c, c + r, c), fill=col, width=4)
        d.line((c + r - 8, c - 7, c + r, c), fill=col, width=4)
        d.line((c + r - 8, c + 7, c + r, c), fill=col, width=4)
    canvas.alpha_composite(hi.resize((size, size), Image.Resampling.LANCZOS), (cx - size // 2, cy - size // 2))


def draw_translucent_line(
    canvas: Image.Image,
    xy: tuple[float, float, float, float],
    fill: tuple[int, int, int, int],
    width: int = 1,
) -> None:
    """Alpha-blend a hairline onto an RGBA canvas without overwriting destination alpha."""
    x0, y0, x1, y1 = xy
    bx0, by0 = max(0, int(min(x0, x1)) - width), max(0, int(min(y0, y1)) - width)
    bx1, by1 = min(canvas.width, int(max(x0, x1)) + width + 2), min(canvas.height, int(max(y0, y1)) + width + 2)
    if bx1 <= bx0 or by1 <= by0:
        return
    ov = Image.new("RGBA", (bx1 - bx0, by1 - by0), (0, 0, 0, 0))
    ImageDraw.Draw(ov).line((x0 - bx0, y0 - by0, x1 - bx0, y1 - by0), fill=fill, width=width)
    canvas.alpha_composite(ov, (bx0, by0))


def draw_translucent_pill(
    canvas: Image.Image,
    rect: tuple[int, int, int, int],
    fill: tuple[int, int, int, int],
    radius: int = 3,
) -> None:
    """Alpha-blend a rounded pill onto an RGBA canvas cleanly."""
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    if w <= 0 or h <= 0:
        return
    ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    ImageDraw.Draw(ov).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=fill)
    canvas.alpha_composite(ov, (x0, y0))


# -------------------- MODERN FLOATING GLASS DOCK ----------------------------

def draw_modern_dock(
    canvas: Image.Image,
    view_id: int,
    auto_cycle: bool,
    hits: list[HitZone],
    ctx_label: str | None = None,
    ctx_action: str | None = None,
    ctx_color: tuple[int, int, int] = M_ACCENT,
) -> None:
    """Sleek borderless Apple/Nest-style bottom navigation dock (no harsh neon outlines)."""
    y0 = SCREEN_H - NAV_H
    strip = Image.new("RGBA", (SCREEN_W, NAV_H), (11, 18, 29, 244))
    sd = ImageDraw.Draw(strip)
    sd.line((0, 0, SCREEN_W, 0), fill=(255, 255, 255, 36), width=1)
    canvas.alpha_composite(strip, (0, y0))

    # Fixed menu and home targets stay in the same place across apps.
    draw_glass_surface(canvas, (10, y0 + 5, 44, SCREEN_H - 5), radius=10, fill=(255, 255, 255, 25), border=(255, 255, 255, 47), shadow=False)
    draw_glass_surface(canvas, (50, y0 + 4, 129, SCREEN_H - 4), radius=12, fill=(*M_ACCENT, 34), border=(*M_ACCENT, 68), shadow=False)
    hits.append(HitZone(0, y0, 46, SCREEN_H, "prev"))
    hits.append(HitZone(48, y0, 131, SCREEN_H, "launcher"))
    show_home = view_id != VIEW_HOME and VIEW_HOME in canvas.info.get("navigation_order", ())
    if show_home:
        draw_glass_surface(canvas, (136, y0 + 4, 216, SCREEN_H - 4), radius=12,
                           fill=(*M_MINT, 25), border=(*M_MINT, 55), shadow=False)
        hits.append(HitZone(133, y0, 219, SCREEN_H, "goto", VIEW_HOME))

    # Right: optional soft context pill + Next button
    if ctx_label and ctx_action:
        draw_glass_surface(canvas, (356, y0 + 5, 430, SCREEN_H - 5), radius=12, fill=(*ctx_color, 30), border=(*ctx_color, 65), shadow=False)
        hits.append(HitZone(354, y0, 432, SCREEN_H, ctx_action))
    draw_glass_surface(canvas, (436, y0 + 5, 470, SCREEN_H - 5), radius=10, fill=(255, 255, 255, 25), border=(255, 255, 255, 47), shadow=False)
    hits.append(HitZone(434, y0, SCREEN_W, SCREEN_H, "next"))

    # Dock labels and icons
    ov = Image.new("RGBA", (SCREEN_W, NAV_H), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    cy = NAV_H // 2
    draw_text(od, (27, cy - 1), "‹", size=23, color=M_TXT, weight="semibold", anchor="mm")
    draw_text(od, (453, cy - 1), "›", size=23, color=M_TXT, weight="semibold", anchor="mm")

    gx, gy = 68, cy
    for dx in (-4, 2):
        for dy in (-4, 2):
            od.rounded_rectangle((gx + dx, gy + dy, gx + dx + 4, gy + dy + 4), radius=1, fill=(*M_ACCENT, 240))

    draw_text(od, (100, cy), "Menu", 13, M_ACCENT, "semibold", "mm")
    if show_home:
        od.line([(147, cy), (153, cy - 6), (159, cy)], fill=M_MINT, width=2)
        od.line([(149, cy), (149, cy + 5), (157, cy + 5), (157, cy)], fill=M_MINT, width=2)
        draw_text(od, (185, cy), "Domov", 12, M_MINT, "semibold", "mm")

    if ctx_label and ctx_action:
        size = 12
        if FONTS.get(size, "semibold").getlength(ctx_label) > 68:
            size = 10
        draw_text(od, (393, cy), ctx_label, size=size, color=ctx_color, weight="semibold", anchor="mm")

    center_x = ((220 if show_home else 132) + (354 if ctx_label else 432)) // 2
    title = VIEW_NAMES[view_id % VIEW_COUNT]
    available = (354 if ctx_label else 432) - (220 if show_home else 132) - 12
    size = 13
    while size > 10 and FONTS.get(size, "semibold").getlength(title) > available:
        size -= 1
    freshness = canvas.info.get("freshness")
    detail = freshness["text"] if freshness else ("↑ Domov" if show_home else "↓ Menu")
    tone = freshness["tone"] if freshness else "muted"
    if auto_cycle:
        detail = "Auto · " + detail
    while FONTS.get(10, "medium").getlength(detail) > available and " · " in detail:
        detail = detail.split(" · ", 1)[1]
    draw_text(od, (center_x, 10), title, size, M_TXT, "semibold", "mm")
    draw_text(od, (center_x, 25), detail, 10, M_AMBER if tone == "warning" else M_MINT if tone == "good" else M_TXT_SUB, "medium", "mm")
    canvas.alpha_composite(ov, (0, y0))
