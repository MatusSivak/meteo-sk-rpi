import json
import math
import time
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from ...constants import VIEW_ORBIT
from ..theme import (
    M_TXT,
    M_TXT_SUB,
    M_AMBER,
    M_MINT,
    M_ACCENT,
    draw_text,
    draw_glass_surface,
    draw_modern_dock,
    HitZone,
)

W, H = 480, 171


def project(lon, lat):
    return round((lon + 180) / 360 * (W - 1)), round((90 - lat) / 180 * (H - 1))


@lru_cache(maxsize=1)
def world():
    # Natural Earth 1:110m land, public domain. Coordinates in fifths of a degree.
    polygons = json.loads((Path(__file__).parents[2] / "assets" / "land.json").read_text())
    land = Image.new("RGB", (W, H), (15, 52, 81))
    d = ImageDraw.Draw(land)
    for polygon in polygons:
        d.polygon([project(x / 5, y / 5) for x, y in polygon], fill=(55, 130, 143), outline=(79, 156, 158))
    return np.asarray(land)


@lru_cache(maxsize=1)
def day_map(lon, lat):
    x = np.radians(np.linspace(-180, 180, W) - lon)
    y = np.radians(np.linspace(90, -90, H))[:, None]
    sine = np.sin(y) * math.sin(math.radians(lat)) + np.cos(y) * math.cos(math.radians(lat)) * np.cos(x)
    shade = 0.33 + 0.67 * np.clip((sine + 0.12) / 0.24, 0, 1)
    return Image.fromarray((world() * shade[:, :, None]).astype("uint8"))


def render_orbit(canvas, state, hits):
    with state.lock:
        data, msg, auto = state.orbit_data, state.orbit_message, state.auto_cycle
        index, names = state.orbit_index, state.orbit_names
    canvas.paste((8, 16, 30, 255), (0, 0, 480, 320))
    d = ImageDraw.Draw(canvas)
    draw_text(d, (14, 20), names[index], 17, M_TXT, "bold", "lm")
    if len(names) > 1:
        draw_glass_surface(canvas, (349, 4, 469, 36), radius=12, fill=(*M_ACCENT, 35), shadow=False)
        draw_text(d, (409, 20), f"Satelit  {index + 1}/{len(names)}  ›", 12, M_ACCENT, "bold", "mm")
        hits.append(HitZone(340, 0, 479, 39, "next_sat"))
    if data:
        canvas.paste(day_map(*(round(v, 1) for v in data["sun"])), (0, 40))
        prev = None
        for i, pair in enumerate(data["path"]):
            x, y = project(*pair)
            y += 40
            if prev and abs(prev[0] - x) < W // 2:
                d.line(
                    (prev, (x, y)), fill=M_AMBER if i <= 20 else (230, 245, 255), width=2 if i <= 20 else 1
                )
            prev = (x, y)
        for pair, col, r in [(data["home"], M_MINT, 3), (data["path"][20], M_AMBER, 5)]:
            x, y = project(*pair)
            y += 40
            d.ellipse((x - r - 3, y - r - 3, x + r + 3, y + r + 3), outline=col, width=1)
            d.ellipse((x - r, y - r, x + r, y + r), fill=col, outline=(9, 20, 30))
        draw_text(
            d,
            (337, 20),
            f"{data['height']} km   •   {data['speed']:,} km/h".replace(",", " "),
            12,
            M_TXT_SUB,
            "medium",
            "rm",
        )
        draw_text(d, (14, 228), "Pozorovanie  •  výhľad na 7 dní", 12, M_TXT_SUB, "medium", "lm")
        draw_text(
            d,
            (465, 228),
            f"Vzdialenosť {data['distance']:,} km".replace(",", " "),
            12,
            M_TXT_SUB,
            "medium",
            "rm",
        )
        event = data.get("pass")
        if event:
            at, duration, alt = event
            left = max(0, int(at - time.time()))
            start = time.strftime("%d. %m.  %H:%M", time.localtime(at))
            countdown = (
                f"o {left // 3600} h {left // 60 % 60:02} min"
                if left >= 60
                else (f"o {left} s" if left else "práve teraz")
            )
            draw_text(d, (14, 260), start, 17, M_TXT, "semibold", "lm")
            draw_text(d, (240, 260), countdown, 15, M_MINT, "bold", "mm")
            draw_text(
                d,
                (465, 260),
                f"{duration // 60}:{duration % 60:02} min  •  {alt}°",
                13,
                M_AMBER,
                "semibold",
                "rm",
            )
        else:
            draw_text(d, (14, 259), "Bez predpovedaného viditeľného preletu", 15, M_TXT, "medium", "lm")
    else:
        draw_text(d, (240, 149), msg or "Počítam dráhu…", 15, M_AMBER, "medium", "mm")
    draw_modern_dock(canvas, VIEW_ORBIT, auto, hits, "Aktuálne", "orbit_refresh", M_MINT)
