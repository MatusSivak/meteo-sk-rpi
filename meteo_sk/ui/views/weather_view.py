"""Views 6, 7, 8, 9: Modern Apple Weather-inspired Current, 12h Spline, 5-Day Gradient Bars, and AQI Arc."""

from __future__ import annotations

import datetime
import math
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from PIL import Image, ImageDraw, ImageFilter

from ...constants import (
    POLLEN_NAMES_SK,
    VIEW_AIR,
    VIEW_DAILY,
    VIEW_HOURLY,
    VIEW_WEATHER,
    aqi_info_sk,
    uv_color,
    weekday_sk,
    wind_dir_sk,
    wmo_label_sk,
)
from ...state import AirData, AirHour, AppState
from ..charting import select_index, select_zone, cursor_line, cursor_point, empty_chart, readable
from ..theme import (
    HitZone,
    M_ACCENT,
    M_AMBER,
    M_CORAL,
    M_MINT,
    M_ORANGE,
    M_PURPLE,
    M_SUN,
    M_TXT,
    M_TXT_MUTED,
    M_TXT_SUB,
    alert_color,
    catmull_rom_points,
    draw_aa_circle,
    draw_glass_surface,
    draw_gradient_bar,
    draw_modern_dock,
    draw_text,
    draw_translucent_line,
    draw_translucent_pill,
    draw_trend_arrow,
    draw_weather_icon,
    make_ambient_bg,
    temp_rgb_smooth,
)


def _wx_bg(key: str = "wx_sky") -> Image.Image:
    return make_ambient_bg(
        key,
        base=(10, 18, 32),
        glows=(
            (110, 75, 220, (34, 108, 206), 85),
            (400, 210, 190, (24, 124, 152), 55),
        ),
    )


# -------------------- VIEW 6: AKTUÁLNE POČASIE ------------------------------

def render_weather_now(canvas: Image.Image, state: AppState, hits: list[HitZone]) -> None:
    canvas.paste(_wx_bg("wx_now"), (0, 0))

    with state.lock:
        fc = state.forecast
        al = state.alert
        rain_near = state.radar.rain_near
        place = state.place_name
        auto_cycle = state.auto_cycle
        status_msg = state.status_msg

    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (16, 14), place, size=16, color=M_TXT, weight="semibold")
    draw_text(draw, (464, 16), datetime.datetime.now().strftime("%H:%M"), size=14, color=M_TXT_SUB, weight="medium", anchor="ra")

    if not fc.valid:
        empty_chart(canvas, "Počasie nie je dostupné" if fc.error else "Načítavam počasie…",
                    fc.error or status_msg, bool(fc.error))
        draw_modern_dock(canvas, VIEW_WEATHER, auto_cycle, hits, ctx_label="Obnoviť", ctx_action="refresh", ctx_color=M_MINT)
        return

    # Left Hero Frosted Card
    draw_glass_surface(
        canvas, (14, 42, 228, 230), radius=18,
        fill=(255, 255, 255, 16), border=(255, 255, 255, 28),
        tint_top=(*temp_rgb_smooth(fc.temp), 28),
    )
    draw_weather_icon(canvas, 68, 102, fc.wmo, fc.is_day, size=74)

    # Right 2x2 Frosted Metric Cards
    cw, ch, gap = 110, 90, 8
    x1, x2 = 238, 238 + cw + gap
    y1, y2 = 42, 42 + ch + gap
    for rx, ry in ((x1, y1), (x2, y1), (x1, y2), (x2, y2)):
        draw_glass_surface(canvas, (rx, ry, rx + cw, ry + ch), radius=16, fill=(255, 255, 255, 14), border=(255, 255, 255, 24))
    draw_trend_arrow(canvas, x1 + 22, y2 + 48, fc.pressure_trend, size=16)

    # Bottom Glass Status Pill
    has_alert = al.valid and al.level > 0
    next_rain_h = next((i for i, h in enumerate(fc.hours[:6]) if h.rain_prob >= 45), -1)
    max_p6 = max((h.rain_prob for h in fc.hours[:6]), default=0)

    if has_alert:
        ac = alert_color(al.level)
        draw_glass_surface(canvas, (14, 240, 466, 274), radius=14, fill=(*ac, 30), border=(*ac, 80), shadow=False)
    elif rain_near:
        draw_glass_surface(canvas, (14, 240, 466, 274), radius=14, fill=(*M_AMBER, 26), border=(*M_AMBER, 70), shadow=False)
    elif next_rain_h >= 0:
        draw_glass_surface(canvas, (14, 240, 466, 274), radius=14, fill=(*M_ACCENT, 26), border=(*M_ACCENT, 70), shadow=False)
    else:
        draw_glass_surface(canvas, (14, 240, 466, 274), radius=14, fill=(255, 255, 255, 11), border=(255, 255, 255, 20), shadow=False)

    draw = ImageDraw.Draw(canvas)
    # Hero copy
    draw_text(draw, (168, 92), f"{round(fc.temp):d}°", size=54, color=M_TXT, weight="display_light", anchor="mm")
    draw_text(draw, (168, 130), f"Pocitovo {round(fc.feels_like):d}°", size=11, color=M_TXT_SUB, anchor="mm")
    draw_text(draw, (121, 168), wmo_label_sk(fc.wmo, fc.is_day), size=16, color=M_TXT, weight="semibold", anchor="mm")
    if fc.days:
        d0 = fc.days[0]
        draw_text(draw, (121, 198), f"Min {round(d0.t_min):d}°   •   Max {round(d0.t_max):d}°", size=12, color=M_ACCENT, weight="medium", anchor="mm")

    # Metrics copy
    draw_text(draw, (x1 + cw // 2, y1 + 18), "Vlhkosť", size=11, color=M_TXT_MUTED, weight="medium", anchor="mm")
    draw_text(draw, (x1 + cw // 2, y1 + 48), f"{fc.humidity}%", size=24, color=M_ACCENT, weight="display_semibold", anchor="mm")
    draw_text(draw, (x1 + cw // 2, y1 + 72), f"Zrážky {fc.rain_mm:.1f} mm", size=10, color=M_TXT_SUB, anchor="mm")

    draw_text(draw, (x2 + cw // 2, y1 + 18), f"Vietor • {wind_dir_sk(fc.wind_deg)}", size=11, color=M_TXT_MUTED, weight="medium", anchor="mm")
    draw_text(draw, (x2 + cw // 2, y1 + 48), f"{round(fc.wind_kmh)}", size=24, color=M_MINT, weight="display_semibold", anchor="mm")
    draw_text(draw, (x2 + cw // 2, y1 + 72), "km/h", size=10, color=M_TXT_SUB, anchor="mm")

    draw_text(draw, (x1 + cw // 2, y2 + 18), "Tlak", size=11, color=M_TXT_MUTED, weight="medium", anchor="mm")
    draw_text(draw, (x1 + 70, y2 + 48), f"{fc.pressure}", size=21, color=M_TXT, weight="display_semibold", anchor="mm")
    tr_lbl = "Stúpa" if fc.pressure_trend > 0 else ("Klesá" if fc.pressure_trend < 0 else "Stály")
    draw_text(draw, (x1 + cw // 2, y2 + 72), f"hPa • {tr_lbl}", size=10, color=M_AMBER, weight="medium", anchor="mm")

    draw_text(draw, (x2 + cw // 2, y2 + 18), "Slnko", size=11, color=M_TXT_MUTED, weight="medium", anchor="mm")
    draw_text(draw, (x2 + cw // 2, y2 + 44), f"↑ {fc.sunrise}", size=14, color=M_SUN, weight="semibold", anchor="mm")
    draw_text(draw, (x2 + cw // 2, y2 + 68), f"↓ {fc.sunset}", size=14, color=M_ACCENT, weight="semibold", anchor="mm")

    # Bottom banner copy
    if has_alert:
        draw_text(draw, (240, 257), f"Výstraha SHMÚ {al.level}. st.: {al.event} {al.until}", size=12, color=alert_color(al.level), weight="semibold", anchor="mm")
    elif rain_near:
        draw_text(draw, (240, 257), "Radar SHMÚ: Zrážky v okolí obce", size=12, color=M_AMBER, weight="semibold", anchor="mm")
    elif next_rain_h >= 0:
        draw_text(draw, (240, 257), f"Očakávaný dážď ({max_p6}%) približne o {next_rain_h + 1} hod.", size=12, color=M_ACCENT, weight="semibold", anchor="mm")
    else:
        upd = datetime.datetime.fromtimestamp(fc.updated_at).strftime("%H:%M") if fc.updated_at else "--:--"
        draw_text(draw, (240, 257), f"Najbližších 6 hodín bez zrážok  •  Aktualizácia {upd}", size=11, color=M_TXT_SUB, anchor="mm")

    draw_modern_dock(canvas, VIEW_WEATHER, auto_cycle, hits, ctx_label="12 hod", ctx_action=f"goto_{VIEW_HOURLY}", ctx_color=M_ACCENT)


# -------------------- VIEW 7: 12-HODINOVÁ PREDPOVEĎ (SMOOTH SPLINE) ---------

def render_weather_hourly(canvas: Image.Image, state: AppState, hits: list[HitZone]) -> None:
    canvas.paste(_wx_bg("wx_12h"), (0, 0))

    with state.lock:
        fc = state.forecast
        place = state.place_name
        auto_cycle = state.auto_cycle
        cursor = state.chart_selection.get("weather")

    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (16, 13), "12-hodinová predpoveď", size=15, color=M_TXT, weight="semibold")
    draw_text(draw, (464, 15), place, size=12, color=M_TXT_SUB, weight="medium", anchor="ra")

    if not fc.valid or len(fc.hours) < 2:
        empty_chart(canvas, "Predpoveď nie je dostupná" if fc.error else "Načítavam 12-hodinovú predpoveď…",
                    fc.error or "Údaje sa obnovia automaticky.", bool(fc.error))
        draw_modern_dock(canvas, VIEW_HOURLY, auto_cycle, hits)
        return

    hours = fc.hours[:12]
    n = len(hours)
    selected = select_index(cursor, n)
    min_t = min(h.temp for h in hours)
    max_t = max(h.temp for h in hours)
    max_p = max(h.rain_prob for h in hours)
    span = max(2.0, max_t - min_t)

    # Top Smooth Spline Card (y=40..176)
    draw_glass_surface(canvas, (14, 40, 466, 176), radius=16, fill=(255, 255, 255, 14), border=(255, 255, 255, 24))
    # Bottom Precipitation Bars Card (y=184..274)
    draw_glass_surface(canvas, (14, 184, 466, 274), radius=16, fill=(255, 255, 255, 14), border=(255, 255, 255, 24))

    x_l, x_r = 36, 444
    y_top, y_bot = 74, 132
    ctrl_pts = []
    for i, h in enumerate(hours):
        x = x_l + i * (x_r - x_l) / (n - 1)
        y = y_bot - (h.temp - min_t) / span * (y_bot - y_top)
        ctrl_pts.append((x, y))

    spline = catmull_rom_points(ctrl_pts, samples_per_seg=10)

    # Soft translucent vertical gradient area under the spline!
    s = 2
    area_hi = Image.new("RGBA", (480 * s, 320 * s), (0, 0, 0, 0))
    ad = ImageDraw.Draw(area_hi)
    base_y = (y_bot + 10) * s
    poly = [(int(px * s), int(py * s)) for px, py in spline] + [(int(x_r * s), base_y), (int(x_l * s), base_y)]
    ad.polygon(poly, fill=(72, 224, 158, 70))

    # Fade alpha vertically from curve down to base_y
    grad_mask = Image.new("L", (480 * s, 320 * s), 0)
    gm_d = ImageDraw.Draw(grad_mask)
    for y_px in range(y_top * s - 8, base_y + 1):
        frac = 1.0 - max(0.0, min(1.0, (y_px - y_top * s) / max(1, base_y - y_top * s)))
        gm_d.line((x_l * s, y_px, x_r * s, y_px), fill=int(255 * frac * 0.78))
    a_ch = area_hi.getchannel("A")
    area_hi.putalpha(Image.composite(grad_mask, Image.new("L", area_hi.size, 0), a_ch))

    # Smooth 2x AA spline stroke
    line_pts = [(px * s, py * s) for px, py in spline]
    for i in range(1, len(line_pts)):
        t_frac = i / max(1, len(line_pts) - 1)
        idx_f = t_frac * (n - 1)
        i0 = min(n - 1, int(idx_f))
        col = temp_rgb_smooth(hours[i0].temp)
        ad.line((line_pts[i - 1], line_pts[i]), fill=(*col, 255), width=6)

    canvas.alpha_composite(area_hi.resize((480, 320), Image.Resampling.LANCZOS))

    # Control nodes & mini weather icons
    for i, ((x, y), h) in enumerate(zip(ctrl_pts, hours)):
        if i % 2 == 0 or i == n - 1:
            draw_aa_circle(canvas, int(round(x)), int(round(y)), 4, fill=(255, 255, 255, 255), outline=(*temp_rgb_smooth(h.temp), 255), outline_w=2)
            draw_weather_icon(canvas, int(round(x)), 157, h.wmo, True, size=26)

    # Smooth 2x AA rounded rain bars
    r_top, r_bot = 208, 248
    bars_hi = Image.new("RGBA", (480 * s, 320 * s), (0, 0, 0, 0))
    bd = ImageDraw.Draw(bars_hi)
    for i, ((x, _), h) in enumerate(zip(ctrl_pts, hours)):
        bh = max(4 if h.rain_prob > 0 else 0, int(round(h.rain_prob * (r_bot - r_top) / 100.0)))
        ix = int(round(x))
        # Subtle full-height track
        bd.rounded_rectangle(((ix - 7) * s, r_top * s, (ix + 7) * s, r_bot * s), radius=5 * s, fill=(255, 255, 255, 10))
        if bh > 0:
            rc = (74, 212, 255, 235) if h.rain_prob >= 55 else (68, 152, 255, 215)
            bd.rounded_rectangle(((ix - 7) * s, (r_bot - bh) * s, (ix + 7) * s, r_bot * s), radius=5 * s, fill=rc)
    canvas.alpha_composite(bars_hi.resize((480, 320), Image.Resampling.LANCZOS))

    # Labels
    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (28, 49), f"Max {max_t:.1f}°", size=11, color=temp_rgb_smooth(max_t), weight="semibold")
    draw_text(draw, (452, 49), f"Min {min_t:.1f}°", size=11, color=temp_rgb_smooth(min_t), weight="semibold", anchor="ra")
    for i, ((x, y), h) in enumerate(zip(ctrl_pts, hours)):
        ix = int(round(x))
        if i % 2 == 0 or i == n - 1:
            draw_text(draw, (ix, int(round(y)) - 14), f"{round(h.temp)}°", size=10, color=M_TXT, weight="semibold", anchor="mm")
        if h.rain_prob >= 25:
            bh = int(round(h.rain_prob * (r_bot - r_top) / 100.0))
            draw_text(draw, (ix, r_bot - bh - 7), f"{h.rain_prob}%", size=9, color=M_ACCENT, weight="semibold", anchor="mm")
        draw_text(draw, (ix, 260), f"{h.hour:02d}", size=10, color=M_TXT if i % 2 == 0 else M_TXT_MUTED, weight="medium", anchor="mm")

    p_lbl = f"Zrážky  •  max {max_p}%" if max_p >= 15 else "Bez zrážok najbližších 12 hodín"
    draw_text(draw, (28, 193), p_lbl, size=11, color=M_ACCENT if max_p >= 40 else M_MINT, weight="semibold")

    select_zone(hits, (15, 40, 465, 275), "weather", x_l, x_r)
    if selected is not None:
        x, y = ctrl_pts[selected]
        slot = hours[selected]
        cursor_line(draw, x, 69, 142)
        cursor_point(draw, x, y, temp_rgb_smooth(slot.temp))
        cursor_line(draw, x, 205, 250)
        cursor_point(draw, x, r_bot - slot.rain_prob * (r_bot-r_top)/100, M_ACCENT)
        draw_glass_surface(canvas, (112, 43, 368, 67), radius=8, fill=(9, 17, 29, 240),
                           border=(*M_ACCENT, 100), shadow=False)
        draw_text(ImageDraw.Draw(canvas), (240, 55),
                  f"{slot.hour:02d}:00  •  {slot.temp:.1f} °C  •  {slot.rain_prob}% dážď".replace(".", ","),
                  11, M_TXT, "semibold", "mm")
    else:
        draw_text(draw, (240, 55), "Ťukni do grafu", 11, M_TXT_SUB, "medium", "mm")
    if fc.error:
        readable(draw, "Neaktuálne", 464, 30, 120, 10, M_AMBER, "rm")

    draw_modern_dock(canvas, VIEW_HOURLY, auto_cycle, hits, ctx_label="5 dní", ctx_action=f"goto_{VIEW_DAILY}", ctx_color=M_AMBER)


# -------------------- VIEW 8: 5-DŇOVÁ PREDPOVEĎ (APPLE WEATHER BARS) --------

def render_weather_daily(canvas: Image.Image, state: AppState, hits: list[HitZone]) -> None:
    canvas.paste(_wx_bg("wx_5d"), (0, 0))

    with state.lock:
        fc = state.forecast
        place = state.place_name
        auto_cycle = state.auto_cycle
        cursor = state.chart_selection.get("daily")

    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (16, 13), "5-dňová predpoveď", size=15, color=M_TXT, weight="semibold")
    upd = datetime.datetime.fromtimestamp(fc.updated_at).strftime("%H:%M") if fc.updated_at else "--:--"
    days = fc.days[:5]
    chosen = select_index(cursor, len(days)) if fc.valid else None
    if chosen is None:
        draw_text(draw, (464, 15), f"{place}  •  {upd}", size=11, color=M_TXT_SUB, weight="medium", anchor="ra")
    else:
        item = days[chosen]
        readable(draw, item.date_str + f"  •  zrážky {item.rain_prob} %", 464, 21, 225, 11, M_TXT, "rm")

    if not fc.valid or not fc.days:
        empty_chart(canvas, "Predpoveď nie je dostupná" if fc.error else "Načítavam 5-dňovú predpoveď…",
                    fc.error or "Údaje sa obnovia automaticky.", bool(fc.error))
        draw_modern_dock(canvas, VIEW_DAILY, auto_cycle, hits)
        return

    # Single unified frosted glass card with clean horizontal dividers (modern iOS Weather look!)
    draw_glass_surface(canvas, (14, 42, 466, 274), radius=18, fill=(255, 255, 255, 14), border=(255, 255, 255, 24))

    if fc.error:
        readable(draw, "Neaktuálne", 464, 32, 130, 10, M_AMBER, "rm")
    g_min = min(d.t_min for d in days)
    g_max = max(d.t_max for d in days)
    span = max(2.0, g_max - g_min)

    row_h = 46
    for i, d in enumerate(days):
        y0 = 43 + i * row_h
        cy = y0 + row_h // 2

        if i == chosen:
            draw_glass_surface(canvas, (20, y0 + 2, 460, y0 + row_h - 2), radius=12, fill=(*M_ACCENT, 35), border=(*M_ACCENT, 111), shadow=False)
        elif i == 0:
            draw_glass_surface(canvas, (20, y0 + 3, 460, y0 + row_h - 3), radius=12, fill=(255, 255, 255, 12), border=(255, 255, 255, 18), shadow=False)
        else:
            draw_translucent_line(canvas, (28, y0, 452, y0), fill=(255, 255, 255, 18), width=1)

        draw_weather_icon(canvas, 134, cy, d.wmo, True, size=34)

        # Apple Weather multi-stop gradient range bar
        bx0, bw = 256, 154
        draw_translucent_pill(canvas, (bx0, cy - 4, bx0 + bw, cy + 4), fill=(255, 255, 255, 26), radius=4)
        p0 = int(round((d.t_min - g_min) / span * bw))
        p1 = min(bw, max(p0 + 14, int(round((d.t_max - g_min) / span * bw))))
        c_lo = temp_rgb_smooth(d.t_min)
        c_mid = temp_rgb_smooth((d.t_min + d.t_max) * 0.5)
        c_hi = temp_rgb_smooth(d.t_max)
        draw_gradient_bar(canvas, bx0 + p0, cy - 4, bx0 + p1, cy + 4, [(0.0, c_lo), (0.5, c_mid), (1.0, c_hi)], radius=4)

        draw = ImageDraw.Draw(canvas)
        day_lbl = "Dnes" if i == 0 else weekday_sk(d.wday, full=True)
        draw_text(draw, (30, cy), day_lbl, size=14, color=M_TXT if i == 0 or i == chosen else M_TXT_SUB, weight="semibold" if i == 0 else "medium", anchor="lm")
        if d.rain_prob >= 15 or chosen == i:
            draw_text(draw, (186, cy), f"{d.rain_prob}%", size=12, color=M_ACCENT, weight="semibold", anchor="mm")
        draw_text(draw, (244, cy), (f"{d.t_min:.1f}°".replace(".", ",") if chosen == i else f"{round(d.t_min):d}°"), size=14, color=M_TXT_SUB, weight="medium", anchor="rm")
        hits.append(HitZone(14, y0, 466, y0 + row_h - 1, "chart_row", ("daily", i / max(1,len(days)-1))))
        draw_text(draw, (450, cy), (f"{d.t_max:.1f}°".replace(".", ",") if chosen == i else f"{round(d.t_max):d}°"), size=14, color=M_TXT, weight="semibold", anchor="rm")

    draw_modern_dock(canvas, VIEW_DAILY, auto_cycle, hits, ctx_label="Ovzdušie", ctx_action=f"goto_{VIEW_AIR}", ctx_color=M_MINT)


# -------------------- VIEW 9: KVALITA OVZDUŠIA (SMOOTH GRADIENT ARC) --------

def _draw_aqi_gradient_arc(canvas: Image.Image, cx: int, cy: int, r: int, aqi: int) -> None:
    """Render a smooth 2x anti-aliased multi-color AQI spectrum arc with glowing thumb dot."""
    s = 2
    sz = (r + 18) * 2
    hi = Image.new("RGBA", (sz * s, sz * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(hi)
    c = sz * s // 2
    rr = r * s
    bbox = (c - rr, c - rr, c + rr, c + rr)
    thick = 11 * s

    # Background muted arc track
    d.arc(bbox, start=140, end=400, fill=(255, 255, 255, 22), width=thick)

    # Multi-stop spectrum segments along 260-degree sweep
    stops = [
        (0.0, M_MINT),
        (0.25, (162, 236, 72)),
        (0.45, M_AMBER),
        (0.65, M_ORANGE),
        (0.85, M_CORAL),
        (1.0, M_PURPLE),
    ]
    steps = 52
    for i in range(steps):
        t = i / float(steps - 1)
        a0 = 140 + t * 260
        a1 = 140 + min(1.0, (i + 1.35) / float(steps - 1)) * 260
        # Interpolate color
        col = stops[-1][1]
        for j in range(1, len(stops)):
            if t <= stops[j][0]:
                f = (t - stops[j - 1][0]) / max(1e-6, stops[j][0] - stops[j - 1][0])
                c0, c1 = stops[j - 1][1], stops[j][1]
                col = (int(c0[0] + (c1[0] - c0[0]) * f), int(c0[1] + (c1[1] - c0[1]) * f), int(c0[2] + (c1[2] - c0[2]) * f))
                break
        d.arc(bbox, start=a0, end=a1, fill=(*col, 235), width=thick)

    # Glowing white thumb marker at current AQI fraction
    frac = max(0.02, min(0.98, aqi / 120.0))
    ang_deg = 140.0 + frac * 260.0
    rad = math.radians(ang_deg)
    tx = c + int(round((rr - thick * 0.5) * math.cos(rad)))
    ty = c + int(round((rr - thick * 0.5) * math.sin(rad)))
    tr = 8 * s
    d.ellipse((tx - tr, ty - tr, tx + tr, ty + tr), fill=(255, 255, 255, 255), outline=(14, 20, 34, 255), width=3)

    arc_img = hi.resize((sz, sz), Image.Resampling.LANCZOS)
    canvas.alpha_composite(arc_img, (cx - sz // 2, cy - sz // 2))


def render_air_quality(canvas: Image.Image, state: AppState, hits: list[HitZone]) -> None:
    canvas.paste(
        make_ambient_bg(
            "air_bg",
            base=(10, 16, 26),
            glows=(
                (115, 155, 190, (36, 154, 118), 72),
                (385, 95, 180, (44, 112, 186), 54),
            ),
        ),
        (0, 0),
    )

    with state.lock:
        aq = state.air
        place = state.place_name
        auto_cycle = state.auto_cycle
        status_msg = state.status_msg
        history_hours = state.air_history_hours
        cursor = state.chart_selection.get("air")

    if history_hours:
        _render_air_history(canvas, aq, place, history_hours, auto_cycle, hits, cursor)
        return

    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (16, 13), f"Kvalita ovzdušia  •  {place}", size=15, color=M_TXT, weight="semibold")

    if not aq.valid:
        empty_chart(canvas, "Ovzdušie nie je dostupné" if aq.error else "Načítavam ovzdušie…",
                    aq.error or status_msg, bool(aq.error))
        draw_modern_dock(canvas, VIEW_AIR, auto_cycle, hits, ctx_label="Obnoviť", ctx_action="refresh", ctx_color=M_MINT)
        return

    lbl, ac = aqi_info_sk(aq.aqi)
    upd = datetime.datetime.fromtimestamp(aq.updated_at).strftime("%H:%M") if aq.updated_at else "--:--"
    draw_text(draw, (464, 15), upd, size=12, color=M_TXT_SUB, weight="medium", anchor="ra")

    # Left EAQI Arc Gauge Glass Card
    draw_glass_surface(canvas, (14, 42, 214, 274), radius=18, fill=(255, 255, 255, 15), border=(255, 255, 255, 26), tint_top=(*ac, 26))
    _draw_aqi_gradient_arc(canvas, 114, 156, 72, aq.aqi)

    # Right 2x2 Metric Glass Cards
    cw, ch, gap = 116, 111, 10
    x1, x2 = 226, 226 + cw + gap
    y1, y2 = 42, 42 + ch + gap
    for rx, ry in ((x1, y1), (x2, y1), (x1, y2), (x2, y2)):
        draw_glass_surface(canvas, (rx, ry, rx + cw, ry + ch), radius=16, fill=(255, 255, 255, 14), border=(255, 255, 255, 24))

    # Colored status dots
    pm25_c = M_CORAL if aq.pm25 >= 25 else (M_AMBER if aq.pm25 >= 15 else M_ACCENT)
    pm10_c = M_CORAL if aq.pm10 >= 50 else (M_AMBER if aq.pm10 >= 30 else M_MINT)
    uv_c = uv_color(aq.uv)
    pol_c = M_CORAL if aq.pollen_max >= 50 else (M_ORANGE if aq.pollen_max >= 20 else M_AMBER)

    draw_aa_circle(canvas, x1 + 18, y1 + 20, 4, fill=(*pm25_c, 255))
    draw_aa_circle(canvas, x2 + 18, y1 + 20, 4, fill=(*pm10_c, 255))
    draw_aa_circle(canvas, x1 + 18, y2 + 20, 4, fill=(*uv_c, 255))
    draw_aa_circle(canvas, x2 + 18, y2 + 20, 4, fill=(*(pol_c if aq.pollen_kind > 0 and aq.pollen_max >= 5 else M_ACCENT), 255))

    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (114, 122), "EAQI", size=11, color=M_TXT_MUTED, weight="semibold", anchor="mm")
    draw_text(draw, (114, 158), str(aq.aqi), size=46, color=M_TXT, weight="display_semibold", anchor="mm")
    draw_text(draw, (114, 198), lbl, size=15, color=ac, weight="semibold", anchor="mm")
    draw_text(draw, (114, 254), "Európsky index", size=10, color=M_TXT_MUTED, anchor="mm")

    draw_text(draw, (x1 + 28, y1 + 20), "PM 2.5", size=11, color=M_TXT_SUB, weight="medium", anchor="lm")
    draw_text(draw, (x1 + cw // 2, y1 + 58), f"{aq.pm25:.1f}", size=28, color=M_TXT, weight="display_semibold", anchor="mm")
    draw_text(draw, (x1 + cw // 2, y1 + 88), "µg/m³", size=11, color=M_TXT_MUTED, anchor="mm")

    draw_text(draw, (x2 + 28, y1 + 20), "PM 10", size=11, color=M_TXT_SUB, weight="medium", anchor="lm")
    draw_text(draw, (x2 + cw // 2, y1 + 58), f"{aq.pm10:.1f}", size=28, color=M_TXT, weight="display_semibold", anchor="mm")
    draw_text(draw, (x2 + cw // 2, y1 + 88), "µg/m³", size=11, color=M_TXT_MUTED, anchor="mm")

    draw_text(draw, (x1 + 28, y2 + 20), "UV Index", size=11, color=M_TXT_SUB, weight="medium", anchor="lm")
    draw_text(draw, (x1 + cw // 2, y2 + 58), f"{aq.uv:.1f}", size=28, color=M_TXT, weight="display_semibold", anchor="mm")
    uv_lbl = "Nízke" if aq.uv < 3 else ("Stredné" if aq.uv < 6 else ("Vysoké" if aq.uv < 8 else "Extrémne"))
    draw_text(draw, (x1 + cw // 2, y2 + 88), uv_lbl, size=11, color=uv_c, weight="semibold", anchor="mm")

    if aq.pollen_kind > 0 and aq.pollen_max >= 5:
        pname = POLLEN_NAMES_SK[aq.pollen_kind] if aq.pollen_kind < len(POLLEN_NAMES_SK) else "Peľ"
        draw_text(draw, (x2 + 28, y2 + 20), f"Peľ • {pname}", size=11, color=M_TXT_SUB, weight="medium", anchor="lm")
        draw_text(draw, (x2 + cw // 2, y2 + 58), str(aq.pollen_max), size=28, color=M_TXT, weight="display_semibold", anchor="mm")
        draw_text(draw, (x2 + cw // 2, y2 + 88), "zŕn / m³", size=11, color=pol_c, weight="medium", anchor="mm")
    else:
        draw_text(draw, (x2 + 28, y2 + 20), "Ozón / NO₂", size=11, color=M_TXT_SUB, weight="medium", anchor="lm")
        draw_text(draw, (x2 + cw // 2, y2 + 54), f"O₃ {round(aq.o3)}", size=17, color=M_TXT, weight="semibold", anchor="mm")
        draw_text(draw, (x2 + cw // 2, y2 + 80), f"NO₂ {round(aq.no2)}", size=15, color=M_TXT_SUB, weight="medium", anchor="mm")

    draw_modern_dock(canvas, VIEW_AIR, auto_cycle, hits, ctx_label="História", ctx_action="air_history", ctx_color=M_MINT)


def _history_series(points: list[AirHour], key: str, start: int, end: int) -> list[tuple[int, float | None]]:
    """An explicit hourly grid preserves gaps and avoids joining across missing data."""
    lookup = {p.stamp: getattr(p, key) for p in points}
    return [(t, lookup.get(t)) for t in range(start, end + 1, 3600)]


def _render_air_history(canvas: Image.Image, aq: AirData, place: str, hours: int,
                        auto_cycle: bool, hits: list[HitZone], cursor=None) -> None:
    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (16, 11), "História ovzdušia", size=18, weight="semibold")
    if cursor is None or not aq.history or not aq.history_end:
        draw_text(draw, (16, 35), place, size=11, color=M_TXT_SUB)
    for x, period, label in ((338, 24, "24 h"), (402, 168, "7 dní")):
        selected = hours == period
        draw_glass_surface(canvas, (x, 10, x + 60, 42), radius=10,
                           fill=(*M_MINT, 54) if selected else (255, 255, 255, 18),
                           border=(*M_MINT, 110) if selected else (255, 255, 255, 35), shadow=False)
        draw_text(ImageDraw.Draw(canvas), (x + 30, 26), label,
                  size=13, color=M_MINT if selected else M_TXT_SUB, weight="semibold", anchor="mm")
        hits.append(HitZone(x, 2, x + 60, 46, "air_period", period))

    if not aq.history or not aq.history_end:
        empty_chart(canvas, "História zatiaľ nie je dostupná",
                    aq.error or "Podrž obrazovku pre obnovenie.", bool(aq.error))
    else:
        end = aq.history_end
        start = end - hours * 3600
        try:
            zone = ZoneInfo(aq.timezone)
        except (ZoneInfoNotFoundError, TypeError, ValueError):
            zone = datetime.timezone.utc

        def local(t: int) -> datetime.datetime:
            return datetime.datetime.fromtimestamp(t, tz=zone)

        selected = select_index(cursor, hours + 1)
        if selected is not None:
            chosen = start + selected * 3600
            d = ImageDraw.Draw(canvas)
            draw_text(d, (16, 35), local(chosen).strftime("%d.%m. %H:%M") + " • vybraný bod", 11, M_TXT, "semibold")
        else:
            draw_text(draw, (190, 36), "Ťukni do grafu", 10, M_TXT_SUB, "medium")
        select_zone(hits, (14, 51, 466, 251), "air", 114, 450)
        # One axis per metric keeps index and concentrations in their correct units.
        for top, key, title, unit, color, minimum, step in (
            (51, "aqi", "EAQI", "index", M_MINT, 60, 20),
            (119, "pm25", "PM 2.5", "µg/m³", M_ACCENT, 30, 10),
            (187, "pm10", "PM 10", "µg/m³", M_AMBER, 50, 10),
        ):
            series = _history_series(aq.history, key, start, end)
            values = [v for _, v in series if v is not None]
            peak = max(values, default=0.0)
            ceiling = max(minimum, math.ceil(peak / step) * step)
            draw_glass_surface(canvas, (14, top, 466, top + 64), radius=11,
                               fill=(255, 255, 255, 13), shadow=False)
            draw = ImageDraw.Draw(canvas)
            draw_text(draw, (25, top + 7), title, size=12, color=color, weight="semibold")
            draw_text(draw, (25, top + 24), unit, size=10, color=M_TXT_MUTED)
            if selected is not None:
                value = series[selected][1]
                summary = "bez dát" if value is None else f"{value:.1f}".replace(".", ",")
            else:
                summary = f"max {peak:.0f}" if values else "bez dát"
            draw_text(draw, (25, top + 43), summary, size=11, color=M_TXT_SUB)
            x0, x1 = 114, 450
            y0, y1 = top + 9, top + 51
            for y, val in ((y0, ceiling), (y1, 0)):
                draw.line((x0, y, x1, y), fill=(70, 87, 100, 255), width=1)
                draw_text(draw, (x0 - 4, y), str(int(val)), size=9, color=M_TXT_MUTED, anchor="rm")
            last = None
            for stamp, v in series:
                if v is None:
                    last = None
                    continue
                x = x0 + round((stamp - start) / (end - start) * (x1 - x0))
                y = y1 - round(v / ceiling * (y1 - y0))
                if last is not None:
                    draw.line((last, (x, y)), fill=(*color, 255), width=2)
                else:
                    draw.ellipse((x - 1, y - 1, x + 1, y + 1), fill=(*color, 255))
                last = (x, y)
            if selected is not None:
                x = x0 + round(selected / hours * (x1-x0))
                cursor_line(draw, x, y0, y1)
                v = series[selected][1]
                if v is not None:
                    cursor_point(draw, x, y1 - round(v/ceiling*(y1-y0)), color)
            if not values:
                draw_text(draw, (282, top + 31), "Údaje nedostupné", size=11,
                          color=M_TXT_MUTED, anchor="mm")

        draw = ImageDraw.Draw(canvas)
        for i in range(5):
            t = start + (end - start) * i // 4
            label = local(t).strftime("%H:%M" if hours == 24 else "%d.%m.")
            draw_text(draw, (114 + 84 * i, 256), label, size=10,
                      color=M_TXT_SUB, anchor="mt")
        source = "CAMS / Open-Meteo · modelové údaje"
        if aq.error:
            source += " · neaktuálne"
        draw_text(draw, (16, 271), source, size=10, color=M_TXT_MUTED)

    draw_modern_dock(canvas, VIEW_AIR, auto_cycle, hits, ctx_label="Aktuálne",
                     ctx_action="air_current", ctx_color=M_MINT)
