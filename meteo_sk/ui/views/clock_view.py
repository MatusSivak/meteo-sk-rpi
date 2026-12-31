"""View 1: Modern Nest Hub / StandBy-inspired Clock Dashboard."""

from __future__ import annotations

import datetime
import time

from PIL import Image, ImageDraw

from ...constants import (
    VIEW_CLOCK, VIEW_WEATHER, VIEW_WASTE, VIEW_RADAR_LOCAL,
    WASTE_KINDS,
    get_meniny_sk,
    weekday_sk,
)
from ...services.weather import astro_daylight_min, moon_phase_info
from ...state import AppState
from ..theme import (
    FONTS,
    HitZone,
    M_ACCENT,
    M_AMBER,
    M_CORAL,
    M_MINT,
    M_SUN,
    M_TXT,
    M_TXT_MUTED,
    M_TXT_SUB,
    alert_color,
    draw_glass_surface,
    draw_modern_dock,
    draw_moon_icon,
    draw_text,
    draw_translucent_pill,
    draw_trend_arrow,
    draw_weather_icon,
    make_ambient_bg,
    temp_rgb_smooth,
)

MONTHS_SK = (
    "januára", "februára", "marca", "apríla", "mája", "júna",
    "júla", "augusta", "septembra", "októbra", "novembra", "decembra",
)


def render_clock(canvas: Image.Image, state: AppState, hits: list[HitZone]) -> None:
    now = datetime.datetime.now()
    with state.lock:
        fc = state.forecast
        al = state.alert
        wd = state.waste
        rain_near = state.radar.rain_near
        place = state.place_name
        district = state.district_name
        lat = state.home_lat if state.located else 48.0439
        night_dim = state.night_dimmed
        auto_cycle = state.auto_cycle
        status_msg = state.status_msg

    # Silky deep ambient backdrop (subtle indigo + warm dusk bloom)
    bg = make_ambient_bg(
        "clock_bg",
        base=(10, 14, 24),
        glows=(
            (95, 55, 190, (44, 82, 186), 80),
            (410, 50, 170, (164, 96, 48), 58),
            (240, 260, 200, (24, 68, 124), 48),
        ),
    )
    canvas.paste(bg, (0, 0))

    has_alert = al.valid and al.level > 0

    # Top-right Daylight Frosted Card
    draw_glass_surface(
        canvas, (292, 14, 466, 118), radius=16,
        fill=(255, 255, 255, 15), border=(255, 255, 255, 26),
        tint_top=(255, 196, 82, 24),
    )

    # Middle 3 Complication Cards (y=128..228)
    y_top, y_bot = 128, 228
    draw_glass_surface(canvas, (14, y_top, 160, y_bot), radius=16, fill=(255, 255, 255, 15), border=(255, 255, 255, 24))
    draw_glass_surface(canvas, (168, y_top, 312, y_bot), radius=16, fill=(255, 255, 255, 15), border=(255, 255, 255, 24))
    draw_glass_surface(canvas, (320, y_top, 466, y_bot), radius=16, fill=(255, 255, 255, 15), border=(255, 255, 255, 24))
    hits.append(HitZone(14, y_top, 160, y_bot, "goto", VIEW_WEATHER))

    # Bottom Priority Glass Pill (y=238..274)
    today_num = (datetime.date.today() - datetime.date(1970, 1, 1)).days
    waste_diff = (wd.events[0].day_num - today_num) if wd.events else 99
    if has_alert:
        ac = alert_color(al.level)
        draw_glass_surface(canvas, (14, 238, 466, 274), radius=14, fill=(*ac, 32), border=(*ac, 85), shadow=False)
    elif 0 <= waste_diff <= 1:
        wc = WASTE_KINDS.get(wd.events[0].kind, WASTE_KINDS[0])[2]
        draw_glass_surface(canvas, (14, 238, 466, 274), radius=14, fill=(*wc, 28), border=(*wc, 75), shadow=False)
        hits.append(HitZone(14, 238, 466, 274, "goto", VIEW_WASTE))
    elif rain_near:
        draw_glass_surface(canvas, (14, 238, 466, 274), radius=14, fill=(*M_ACCENT, 28), border=(*M_ACCENT, 75), shadow=False)
        hits.append(HitZone(14, 238, 466, 274, "goto", VIEW_RADAR_LOCAL))
    else:
        draw_glass_surface(canvas, (14, 238, 466, 274), radius=14, fill=(255, 255, 255, 11), border=(255, 255, 255, 20), shadow=False)

    # Anti-aliased icons & moon
    if fc.valid:
        draw_weather_icon(canvas, 48, y_top + 38, fc.wmo, fc.is_day, size=48)
    phase, illum, mlbl = moon_phase_info(time.time())
    draw_moon_icon(canvas, 202, y_top + 50, 22, phase)
    if fc.valid:
        draw_trend_arrow(canvas, 348, y_top + 50, fc.pressure_trend, size=18)

    # Crisp Inter typography pass
    draw = ImageDraw.Draw(canvas)

    meniny = get_meniny_sk(now.month, now.day)
    date_str = f"{weekday_sk(now.weekday(), full=True)} {now.day}. {MONTHS_SK[now.month - 1]}"
    draw_text(draw, (18, 16), date_str, size=14, color=M_ACCENT, weight="semibold")
    men_str = f"Meniny: {meniny}" + ("  •  Noc" if night_dim else "")
    draw_text(draw, (18, 35), men_str, size=12, color=M_TXT_SUB, weight="medium")

    # Hero Clock Numerals (InterDisplay SemiBold!)
    hhmm = now.strftime("%H:%M")
    ss = now.strftime("%S")
    clk_font = FONTS.get(66, weight="display_semibold")
    hhmm_w = int(draw.textlength(hhmm, font=clk_font))
    draw_text(draw, (16, 48), hhmm, size=66, color=M_TXT, weight="display_semibold")
    draw_text(draw, (16 + hhmm_w + 8, 98), f":{ss}", size=20, color=M_MINT, weight="medium", anchor="ls")

    # Hairline animated seconds progress track (true alpha blended!)
    bx0, by0, bw = 18, 117, 258
    draw_translucent_pill(canvas, (bx0, by0, bx0 + bw, by0 + 4), fill=(255, 255, 255, 28), radius=2)
    sw = max(6, int(bw * (now.second / 59.0)))
    draw_translucent_pill(canvas, (bx0, by0, bx0 + sw, by0 + 4), fill=(*M_MINT, 225), radius=2)
    draw = ImageDraw.Draw(canvas)

    # Daylight Card copy
    yday0 = now.timetuple().tm_yday - 1
    day_min = (fc.sunset_min - fc.sunrise_min) if (fc.valid and fc.sunset_min > fc.sunrise_min) else astro_daylight_min(lat, yday0)
    delta_min = astro_daylight_min(lat, yday0) - astro_daylight_min(lat, yday0 - 1)
    sign = "+" if delta_min >= 0 else ""
    draw_text(draw, (379, 28), place, size=12, color=M_TXT_SUB, weight="medium", anchor="mm")
    draw_text(draw, (379, 56), f"{day_min // 60}h {day_min % 60:02d}m", size=24, color=M_SUN, weight="display_semibold", anchor="mm")
    draw_text(draw, (379, 77), f"Dĺžka dňa ({sign}{delta_min} min)", size=10, color=M_TXT_MUTED, anchor="mm")
    sr = fc.sunrise if fc.valid else "--:--"
    ss_t = fc.sunset if fc.valid else "--:--"
    draw_text(draw, (334, 100), f"↑ {sr}", size=12, color=M_AMBER, weight="semibold", anchor="mm")
    draw_text(draw, (424, 100), f"↓ {ss_t}", size=12, color=M_ACCENT, weight="semibold", anchor="mm")

    # Card 1: Weather
    if fc.valid:
        draw_text(draw, (114, y_top + 32), f"{round(fc.temp):d}°", size=30, color=temp_rgb_smooth(fc.temp), weight="display_semibold", anchor="mm")
        draw_text(draw, (114, y_top + 56), f"Pocit {round(fc.feels_like):d}°", size=11, color=M_TXT_MUTED, anchor="mm")
        sub = f"Dážď {fc.hours[0].rain_prob}% • {fc.humidity}%" if (fc.hours and fc.hours[0].rain_prob >= 20) else f"Vlhkosť {fc.humidity}% • {round(fc.wind_kmh)} km/h"
        draw_text(draw, (87, y_top + 81), sub, size=10, color=M_ACCENT if (fc.hours and fc.hours[0].rain_prob >= 20) else M_TXT_SUB, weight="medium", anchor="mm")
    else:
        draw_text(draw, (87, y_top + 34), "Počasie", size=12, color=M_TXT_MUTED, weight="medium", anchor="mm")
        draw_text(draw, (87, y_top + 62), "--°", size=24, color=M_TXT_MUTED, anchor="mm")

    # Card 2: Moon
    draw_text(draw, (268, y_top + 26), "Mesiac", size=11, color=M_TXT_MUTED, weight="medium", anchor="mm")
    draw_text(draw, (268, y_top + 52), f"{illum}%", size=22, color=M_SUN, weight="display_semibold", anchor="mm")
    draw_text(draw, (268, y_top + 76), mlbl, size=12, color=M_TXT, weight="medium", anchor="mm")

    # Card 3: Pressure
    draw_text(draw, (393, y_top + 24), "Tlak", size=11, color=M_TXT_MUTED, weight="medium", anchor="mm")
    if fc.valid:
        draw_text(draw, (414, y_top + 51), f"{fc.pressure}", size=24, color=M_TXT, weight="display_semibold", anchor="mm")
        tr_lbl = "Stúpa" if fc.pressure_trend > 0 else ("Klesá" if fc.pressure_trend < 0 else "Stály")
        tr_col = M_MINT if fc.pressure_trend > 0 else (M_CORAL if fc.pressure_trend < 0 else M_AMBER)
        draw_text(draw, (393, y_top + 78), f"hPa  •  {tr_lbl}", size=11, color=tr_col, weight="semibold", anchor="mm")
    else:
        draw_text(draw, (393, y_top + 54), "---- hPa", size=16, color=M_TXT_MUTED, anchor="mm")

    # Bottom status banner text
    if has_alert:
        ac = alert_color(al.level)
        until = f" ({al.until})" if al.until else ""
        draw_text(draw, (240, 256), f"Výstraha SHMÚ {al.level}. st.: {al.event} • {district}{until}", size=12, color=ac, weight="semibold", anchor="mm")
    elif 0 <= waste_diff <= 1:
        ev0 = wd.events[0]
        wname, _, wcol, _ = WASTE_KINDS.get(ev0.kind, WASTE_KINDS[0])
        when = "Dnes" if waste_diff == 0 else "Zajtra"
        draw_text(draw, (240, 256), f"Odvoz odpadu {when.lower()}: {wname}  •  Vylož do 05:00", size=12, color=wcol, weight="semibold", anchor="mm")
    elif rain_near:
        draw_text(draw, (240, 256), "Radar SHMÚ: Zrážky v okolí do 25 km", size=12, color=M_ACCENT, weight="semibold", anchor="mm")
    else:
        next_w = ""
        if wd.events:
            ev0 = wd.events[0]
            _, wshort, _, _ = WASTE_KINDS.get(ev0.kind, WASTE_KINDS[0])
            next_w = f"Najbližší odvoz: {wshort} za {max(0, ev0.day_num - today_num)} dní"
        msg = next_w if (status_msg == "OK" and next_w) else status_msg
        draw_text(draw, (240, 256), msg, size=12, color=M_TXT_SUB, weight="medium", anchor="mm")

    draw_modern_dock(canvas, VIEW_CLOCK, auto_cycle, hits, ctx_label="Obnoviť", ctx_action="refresh", ctx_color=M_MINT)
