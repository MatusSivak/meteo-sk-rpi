"""View 2: Modern Glass-Cockpit Flight Radar Pro (ForeFlight / Flightradar24 inspired)."""

from __future__ import annotations

import math
import time
from functools import lru_cache

from PIL import Image, ImageDraw, ImageOps

from ...constants import (
    AIRPORTS,
    FLIGHT_RANGES_KM,
    SLOVAKIA_EDGE,
    VIEW_FLIGHTS,
)
from ...services.flights import get_cached_route, observed_track, prediction
from ...services.flight_photos import photo_key
from ...state import AppState, Flight
from ..theme import (
    HitZone,
    FONTS,
    M_ACCENT,
    M_AMBER,
    M_CORAL,
    M_MINT,
    M_ORANGE,
    M_SUN,
    M_TEAL,
    M_TXT,
    M_TXT_MUTED,
    M_TXT_SUB,
    draw_aa_circle,
    draw_flight_jet,
    draw_glass_surface,
    draw_modern_dock,
    draw_text,
    draw_translucent_line,
    make_ambient_bg,
)

_SCOPE_CACHE: dict[tuple[int, int, int], Image.Image] = {}


def _flight_alt_color(f: Flight) -> tuple[int, int, int]:
    if f.emergency:
        return M_CORAL
    if f.on_ground:
        return (124, 138, 156)
    if f.alt_m < 2500:
        return M_ORANGE
    if f.alt_m < 6000:
        return M_AMBER
    if f.alt_m < 9500:
        return M_MINT
    return M_ACCENT


def _get_scope_base(scx: int, scy: int, scope_r: int) -> Image.Image:
    key = (scx, scy, scope_r)
    cached = _SCOPE_CACHE.get(key)
    if cached is not None:
        return cached
    s = 2
    sz = (scope_r + 14) * 2
    hi = Image.new("RGBA", (sz * s, sz * s), (0, 0, 0, 0))
    d = ImageDraw.Draw(hi)
    c = sz * s // 2
    r = scope_r * s
    r2 = int(r * 2 / 3)
    r1 = int(r / 3)

    # Outer soft glass bezel
    d.ellipse((c - r - 8, c - r - 8, c + r + 8, c + r + 8), fill=(12, 22, 34, 210), outline=(255, 255, 255, 32), width=2)
    # Concentric deep oceanic radar discs
    d.ellipse((c - r, c - r, c + r, c + r), fill=(10, 20, 32, 235), outline=(86, 186, 255, 95), width=2)
    d.ellipse((c - r2, c - r2, c + r2, c + r2), fill=(13, 25, 40, 235), outline=(86, 186, 255, 48), width=2)
    d.ellipse((c - r1, c - r1, c + r1, c + r1), fill=(16, 31, 48, 235), outline=(86, 186, 255, 48), width=2)
    # Delicate crosshairs
    d.line((c - r + 10, c, c + r - 10, c), fill=(255, 255, 255, 20), width=2)
    d.line((c, c - r + 10, c, c + r - 10), fill=(255, 255, 255, 20), width=2)

    img = hi.resize((sz, sz), Image.Resampling.LANCZOS)
    _SCOPE_CACHE[key] = img
    return img


def _clip_route_leg(sx: float, sy: float, ex: float, ey: float,
                    cx: float, cy: float, r: float) -> tuple[float, float] | None:
    """Clip a line from an in-scope aircraft to the circular radar border."""
    x, y = sx - cx, sy - cy
    if x*x + y*y > r*r:
        return None
    dx, dy = ex-sx, ey-sy
    length2 = dx*dx + dy*dy
    if length2 < 0.01:
        return None
    if (ex-cx)**2 + (ey-cy)**2 <= r*r:
        return ex, ey
    b = x*dx + y*dy
    c = x*x + y*y - r*r
    t = (-b + math.sqrt(max(0.0, b*b - length2*c))) / length2
    t = min(1.0, max(0.0, t))
    return sx + dx*t, sy + dy*t


def _clip_track_segment(sx, sy, ex, ey, cx, cy, r):
    """Clip an observed segment even if both endpoints lie outside the scope."""
    dx, dy = ex-sx, ey-sy
    length2 = dx*dx+dy*dy
    if length2 < .01:
        return None
    x, y = sx-cx, sy-cy
    b = x*dx+y*dy
    c = x*x+y*y-r*r
    disc = b*b-length2*c
    if disc < 0:
        return None
    a = max(0.,(-b-math.sqrt(disc))/length2)
    z = min(1.,(-b+math.sqrt(disc))/length2)
    if a >= z:
        return None
    return (sx+dx*a,sy+dy*a, sx+dx*z,sy+dy*z)


def _draw_route_leg(draw, sx, sy, ex, ey, color, dashed, width):
    if not dashed:
        draw.line((sx, sy, ex, ey), fill=color, width=width)
        return
    step, dash = 10.0, 5.0
    distance = math.hypot(ex-sx, ey-sy)
    if distance < 0.01:
        return
    dx, dy = (ex-sx)/distance, (ey-sy)/distance
    for start in range(0, math.ceil(distance), int(step)):
        end = min(distance, start + dash)
        draw.line((sx+dx*start, sy+dy*start, sx+dx*end, sy+dy*end),
                  fill=color, width=width)


def _fit_text(value,width,size=11):
    font=FONTS.get(size,"medium")
    if font.getlength(value)<=width:return value
    while value and font.getlength(value+"…")>width:value=value[:-1]
    return value+"…"


@lru_cache(maxsize=32)
def _photo_qr(source):
    import qrcode
    code=qrcode.make(source).convert("RGB")
    code.thumbnail((116,116),Image.Resampling.NEAREST)
    return code


def _photo_full(canvas,photo,hits):
    """Large photo with complete attribution and source QR. Tap anywhere exits."""
    photo_fit=ImageOps.contain(photo.image,(336,220))
    canvas.paste(photo_fit,((346-photo_fit.width)//2,(230-photo_fit.height)//2))
    code=_photo_qr(photo.source)
    canvas.paste(code,(350+(120-code.width)//2,48))
    d=ImageDraw.Draw(canvas)
    draw_text(d,(410,30),"Zdroj fotografie",size=11,color=M_TXT_SUB,anchor="mm")
    draw_text(d,(410,180),"Wikimedia Commons",size=10,color=M_MINT,anchor="mm")
    draw_text(d,(410,200),"QR · originál",size=11,color=M_TXT_SUB,anchor="mm")
    draw_text(d,(12,238),_fit_text(photo.label,456,15),size=15,color=M_TXT,weight="semibold")
    # Render the full creator string across compact lines, not merely a truncated credit.
    words=photo.artist.split(" ");lines=[""]
    for word in words:
        line=(lines[-1]+" "+word).strip()
        if FONTS.get(11,"medium").getlength(line)>450 and lines[-1]:lines.append(word)
        else:lines[-1]=line
    for i,line in enumerate(lines[:3]):
        draw_text(d,(12,258+i*13),_fit_text(line,456,11),size=11,color=M_TXT_SUB)
    draw_text(d,(12,300),photo.licence+" · zmenšený náhľad",size=11,color=M_MINT)
    draw_text(d,(468,300),"Ťukni pre návrat",size=11,color=M_TXT_SUB,anchor="ra")
    hits.append(HitZone(0,0,480,320,"flight_photo_close"))


def _photo_card(canvas,photo,f,rt,rx0,rx1,hits):
    d=ImageDraw.Draw(canvas)
    badge=f.aircraft_type or f.registration or "LET"
    draw_text(d,(rx0+12,69),_fit_text(f.call,112,16),size=16,color=M_TXT,weight="semibold")
    draw_text(d,(rx1-10,74),badge,size=10,color=M_ACCENT,anchor="ra")
    pic=ImageOps.contain(photo.image,(166,78))
    canvas.paste(pic,(rx0+(rx1-rx0-pic.width)//2,90+(78-pic.height)//2))
    d=ImageDraw.Draw(canvas)
    draw_text(d,(rx0+9,170),_fit_text(photo.label,166,10),size=10,color=M_SUN)
    short_author=photo.artist.removeprefix("Photograph by ").split(" (",1)[0].strip()
    licence_width=FONTS.get(9,"medium").getlength(photo.licence)
    draw_text(d,(rx0+9,183),_fit_text("© "+short_author,max(60,166-licence_width-8),9),size=9,color=M_TXT_SUB)
    draw_text(d,(rx1-9,183),photo.licence,size=9,color=M_TXT_SUB,anchor="ra")
    route=(rt.origin+" → "+rt.dest) if rt and rt.found else (f.registration or "Trasa nedostupná")
    draw_text(d,(rx0+9,195),_fit_text(route,166,11),size=11,color=M_MINT,weight="semibold")
    alt="Zem" if f.on_ground else f"{f.alt_m/1000:.1f} km"
    course="—" if f.heading is None else f"{f.heading:03d}°"
    draw_text(d,(rx0+9,207),_fit_text(f"{alt} · {f.speed_kmh} km/h · {course}",166,10),size=10,color=M_TXT_SUB)
    hits.append(HitZone(rx0,60,rx1,218,"flight_photo_full",photo.key))


def render_flights(canvas: Image.Image, state: AppState, hits: list[HitZone]) -> None:
    canvas.paste(
        make_ambient_bg(
            "flight_bg",
            base=(9, 14, 24),
            glows=(
                (144, 142, 220, (24, 96, 148), 85),
                (400, 90, 170, (36, 78, 152), 54),
            ),
        ),
        (0, 0),
    )

    with state.lock:
        fl = state.flights
        lat0 = state.home_lat if state.located else 48.1486
        lon0 = state.home_lon if state.located else 17.1077
        r_idx = fl.range_idx % 3
        range_km = float(FLIGHT_RANGES_KM[r_idx])
        sweep_deg = fl.sweep_deg
        aircraft = list(fl.aircraft)
        valid = fl.valid
        updated_at = fl.updated_at
        locked_call = fl.locked_call
        err_msg = fl.error
        auto_cycle = state.auto_cycle
        full=fl.photos.get(fl.photo_full_key)
    if full and full.status=="ok" and full.image is not None:
        _photo_full(canvas,full,hits)
        return

    scx, scy, scope_r = 144, 142, 126
    r1, r2 = int(scope_r / 3), int(scope_r * 2 / 3)
    px_per_km = scope_r / range_km
    cos_lat = math.cos(math.radians(lat0))

    # Composite cached 2x AA radar scope
    scope_img = _get_scope_base(scx, scy, scope_r)
    canvas.alpha_composite(scope_img, (scx - scope_img.width // 2, scy - scope_img.height // 2))

    # Smooth translucent cyan sweep wedge
    ov = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    pil_deg = (sweep_deg - 90) % 360
    for span_a, alpha in ((42, 14), (26, 22), (14, 34), (5, 52)):
        od.pieslice(
            (scx - scope_r + 2, scy - scope_r + 2, scx + scope_r - 2, scy + scope_r - 2),
            start=pil_deg - span_a,
            end=pil_deg,
            fill=(*M_TEAL, alpha),
        )
    s_rad = math.radians(sweep_deg)
    od.line((scx, scy, scx + int((scope_r - 2) * math.sin(s_rad)), scy - int((scope_r - 2) * math.cos(s_rad))), fill=(*M_ACCENT, 175), width=2)

    # Slovakia border silhouette inside scope
    sk_pts = []
    for lon_m, lat_m in SLOVAKIA_EDGE:
        de = (lon_m * 0.001 - lon0) * 111.320 * cos_lat
        dn = (40.0 + lat_m * 0.001 - lat0) * 111.132
        sk_pts.append((scx + de * px_per_km, scy - dn * px_per_km))
    for i in range(1, len(sk_pts)):
        x0, y0 = sk_pts[i - 1]
        x1, y1 = sk_pts[i]
        if (x0 - scx) ** 2 + (y0 - scy) ** 2 <= (scope_r - 3) ** 2 and (x1 - scx) ** 2 + (y1 - scy) ** 2 <= (scope_r - 3) ** 2:
            od.line((x0, y0, x1, y1), fill=(130, 176, 214, 72), width=1)
    canvas.alpha_composite(ov)

    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (scx, scy - scope_r + 10), "N", size=10, color=M_ACCENT, weight="semibold", anchor="mm")
    draw_text(draw, (scx + scope_r - 10, scy), "E", size=9, color=M_TXT_MUTED, weight="medium", anchor="mm")
    draw_text(draw, (scx - scope_r + 10, scy), "W", size=9, color=M_TXT_MUTED, weight="medium", anchor="mm")
    draw_text(draw, (scx + r1 + 3, scy + 4), f"{int(range_km // 3)}", size=9, color=(108, 152, 186))
    draw_text(draw, (scx + r2 + 3, scy + 4), f"{int(range_km * 2 // 3)}", size=9, color=(108, 152, 186))

    # Airports
    for code, alat, alon in AIRPORTS:
        de = (alon - lon0) * 111.320 * cos_lat
        dn = (alat - lat0) * 111.132
        ax = int(round(scx + de * px_per_km))
        ay = int(round(scy - dn * px_per_km))
        if (ax - scx) ** 2 + (ay - scy) ** 2 <= (scope_r - 12) ** 2:
            draw_aa_circle(canvas, ax, ay, 3, fill=(*M_ACCENT, 160))
            draw = ImageDraw.Draw(canvas)
            draw_text(draw, (ax + 6, ay - 5), code, size=9, color=(148, 184, 212), weight="medium")

    # Home dot
    draw_aa_circle(canvas, scx, scy, 4, fill=(*M_MINT, 255), outline=(255, 255, 255, 220), glow=(*M_MINT, 90))

    # Plot last received positions, never silently move a marker into the forecast.
    now = time.monotonic()
    def project(lat, lon):
        return (scx + (lon - lon0)*111.320*cos_lat*px_per_km,
                scy - (lat - lat0)*111.132*px_per_km)
    screen_pts: list[tuple[int, int, int, float, tuple[int, int, int]]] = []
    in_scope_indices: list[int] = []
    focus_idx = -1
    auto_focus = -1

    for idx, f in enumerate(aircraft):
        de = (f.lon - lon0) * 111.320 * cos_lat
        dn = (f.lat - lat0) * 111.132
        dist = math.hypot(de, dn)
        sx = int(round(scx + de * px_per_km))
        sy = int(round(scy - dn * px_per_km))
        in_sc = (sx - scx) ** 2 + (sy - scy) ** 2 <= (scope_r - 6) ** 2
        col = _flight_alt_color(f)
        if in_sc:
            in_scope_indices.append(idx)
            screen_pts.append((idx, sx, sy, dist, col))
            if auto_focus < 0 and not f.on_ground:
                auto_focus = idx
            if locked_call and f.call == locked_call:
                focus_idx = idx

    if focus_idx < 0:
        focus_idx = auto_focus if auto_focus >= 0 else (in_scope_indices[0] if in_scope_indices else (0 if aircraft else -1))
        with state.lock:
            state.flights.locked_call = ""
            state.flights.focus_idx = focus_idx
    else:
        with state.lock:
            state.flights.focus_idx = focus_idx

    with state.lock:
        state.flight_screen_pts = [(idx, sx, sy) for idx, sx, sy, _, _ in screen_pts]

    # Last five minutes of actual received positions; dashed two-minute heading
    # estimate generated separately and never used as observed history.
    track_overlay = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    rd = ImageDraw.Draw(track_overlay)
    for idx, sx, sy, _, col in sorted(screen_pts, key=lambda p: p[0] == focus_idx):
        f = aircraft[idx]
        with state.lock:
            observed = observed_track(state, f, now)
        color = M_SUN if idx == focus_idx else col
        alpha = 220 if idx == focus_idx else 110
        width = 2 if idx == focus_idx else 1
        coords = [project(lat, lon) for lat, lon in observed]
        for (x0,y0),(x1,y1) in zip(coords,coords[1:]):
            leg = _clip_track_segment(x0,y0,x1,y1,scx,scy,scope_r-2)
            if leg:
                _draw_route_leg(rd, *leg, (*color,alpha), False, width)
        offset = prediction(f, now)
        if offset is not None:
            end = _clip_route_leg(sx, sy, sx + offset[0]*px_per_km,
                                  sy - offset[1]*px_per_km, scx, scy, scope_r-2)
            if end is not None:
                _draw_route_leg(rd, sx, sy, *end, (*color,alpha), True, width)
    canvas.alpha_composite(track_overlay)

    # Focus ring and crisp 2x AA silhouettes
    for idx, sx, sy, _, col in reversed(screen_pts):
        f = aircraft[idx]
        if f.on_ground:
            draw_aa_circle(canvas, sx, sy, 3, fill=(*col, 220))
            continue
        if idx == focus_idx:
            fc_col = M_CORAL if f.emergency else (M_SUN if locked_call else M_TXT)
            draw_aa_circle(canvas, sx, sy, 14, fill=(*fc_col, 26), outline=(*fc_col, 185), outline_w=1)
        if f.heading is None:
            # Unknown ADS-B direction: no north-facing guess.
            draw_aa_circle(canvas, sx, sy, 5, fill=(*col, 230), outline=(9, 18, 30, 255))
        else:
            draw_flight_jet(canvas, sx, sy, f.heading, col, is_prop=(0 < f.speed_kmh < 230), scale=1.0)

    # Clean collision-checked callsigns
    draw = ImageDraw.Draw(canvas)
    used_boxes: list[tuple[int, int, int, int]] = []
    lbl_cnt = 0
    for idx, sx, sy, _, col in screen_pts:
        f = aircraft[idx]
        if f.on_ground or lbl_cnt >= 7:
            continue
        lw = len(f.call) * 6 + 6
        lh = 12
        # Keep callsign labels clear of the distinctive nose even on northbound jets.
        for ox, oy in ((0, -25), (0, 16), (lw // 2 + 16, -4), (-(lw // 2 + 16), -4)):
            bx0, by0 = sx + ox - lw // 2, sy + oy
            bx1, by1 = bx0 + lw, by0 + lh
            if (bx0 - scx) ** 2 + (by0 - scy) ** 2 > (scope_r - 8) ** 2 or (bx1 - scx) ** 2 + (by1 - scy) ** 2 > (scope_r - 8) ** 2:
                continue
            if any(bx0 < ux1 and bx1 > ux0 and by0 < uy1 and by1 > uy0 for ux0, uy0, ux1, uy1 in used_boxes):
                continue
            used_boxes.append((bx0, by0, bx1, by1))
            draw_text(draw, (sx + ox, sy + oy), f.call, size=9, color=M_TXT if idx == focus_idx else col, weight="semibold", anchor="mt")
            lbl_cnt += 1
            break

    with state.lock:
        selected_photo = (state.flights.photos.get(photo_key(aircraft[focus_idx]))
                          if valid and 0<=focus_idx<len(aircraft) and locked_call==aircraft[focus_idx].call else None)
    photo_ready=bool(selected_photo and selected_photo.status=="ok" and selected_photo.image is not None)
    # Right Frosted Telemetry Column (x=284..468)
    rx0, rx1 = 284, 468
    draw_glass_surface(canvas, (rx0, 12, rx1, 52), radius=14, fill=(255, 255, 255, 14), border=(255, 255, 255, 24), shadow=False)

    if not valid or focus_idx < 0 or focus_idx >= len(aircraft):
        draw_glass_surface(canvas, (rx0, 60, rx1, 218), radius=16, fill=(255, 255, 255, 14), border=(255, 255, 255, 24))
    else:
        f = aircraft[focus_idx]
        col = _flight_alt_color(f)
        draw_glass_surface(
            canvas, (rx0, 60, rx1, 218), radius=16,
            fill=(255, 255, 255, 15), border=(*col, 72),
            tint_top=(*col, 28),
        )
        if not photo_ready:hits.append(HitZone(rx0, 60, rx1, 218, "flight_next"))

    # Bottom right soft pill actions
    draw_glass_surface(canvas, (rx0, 226, rx0 + 88, 272), radius=14, fill=(*M_ACCENT, 26), border=(*M_ACCENT, 68), shadow=False)
    draw_glass_surface(canvas, (rx0 + 96, 226, rx1, 272), radius=14, fill=(*M_MINT, 26), border=(*M_MINT, 68), shadow=False)
    hits.append(HitZone(rx0, 226, rx0 + 88, 272, "flight_next"))
    hits.append(HitZone(rx0 + 96, 226, rx1, 272, "flight_range"))

    draw = ImageDraw.Draw(canvas)
    shown_n = len(in_scope_indices) if valid else 0
    draw_text(draw, (rx0 + 12, 24), "Lety v okolí", size=11, color=M_TXT_SUB, weight="medium", anchor="lm")
    draw_text(draw, (rx1 - 12, 24), f"{int(range_km)} km", size=12, color=M_ACCENT, weight="semibold", anchor="rm")
    draw_text(draw, (rx0 + 12, 40), f"{shown_n} aktívnych", size=12, color=M_TXT, weight="semibold", anchor="lm")

    # Altitude legend pills
    for i, c in enumerate((M_ORANGE, M_AMBER, M_MINT, M_ACCENT)):
        lx = rx1 - 58 + i * 12
        draw.rounded_rectangle((lx, 38, lx + 9, 42), radius=2, fill=(*c, 230))

    if not valid:
        draw_text(draw, ((rx0 + rx1) // 2, 128), err_msg or "Načítavam ADS-B...", size=13, color=M_AMBER if err_msg else M_TXT, weight="medium", anchor="mm")
        draw_text(draw, ((rx0 + rx1) // 2, 150), "adsb.fi / adsb.lol", size=11, color=M_TXT_MUTED, anchor="mm")
    elif focus_idx < 0 or focus_idx >= len(aircraft):
        draw_text(draw, ((rx0 + rx1) // 2, 130), "Čisté nebo", size=16, color=M_MINT, weight="semibold", anchor="mm")
        draw_text(draw, ((rx0 + rx1) // 2, 154), "Skús zväčšiť dosah", size=11, color=M_TXT_SUB, anchor="mm")
    elif photo_ready:
        f=aircraft[focus_idx]
        _photo_card(canvas,selected_photo,f,get_cached_route(state,f.call),rx0,rx1,hits)
    else:
        f = aircraft[focus_idx]
        col = _flight_alt_color(f)
        draw_text(draw, (rx0 + 14, 72), f.call, size=20, color=M_CORAL if f.emergency else M_TXT, weight="display_semibold")
        badge = f"SQ {f.squawk:04d}" if f.emergency else (f.aircraft_type or "LET")
        draw_text(draw, (rx1 - 12, 77), badge, size=11, color=M_CORAL if f.emergency else M_ACCENT, weight="semibold", anchor="ra")

        rt = get_cached_route(state, f.call)
        if rt and rt.found:
            draw_text(draw, (rx0 + 14, 100), f"{rt.origin}  →  {rt.dest}", size=15, color=M_SUN, weight="semibold")
            info = "Medzipristátie – trasa nejasná" if rt.via_airport else (rt.airline or "Orientačná trasa")
            draw_text(draw, (rx0 + 14, 119), info, size=11, color=M_TXT_SUB)
        elif rt or not f.route_callsign:
            draw_text(draw, (rx0 + 14, 102), "Trasa nedostupná", size=11, color=M_TXT_MUTED)
        else:
            draw_text(draw, (rx0 + 14, 102), "Hľadám trasu...", size=11, color=M_TXT_MUTED)

        if selected_photo:
            draw_text(draw,(rx0+14,130),"Hľadám foto…" if selected_photo.status=="pending" else "Foto nedostupná",size=9,color=M_TXT_MUTED)
        draw_translucent_line(canvas, (rx0 + 12, 138, rx1 - 12, 138), fill=(255, 255, 255, 22), width=1)
        draw = ImageDraw.Draw(canvas)
        alt_str = "Zem" if f.on_ground else (f"{f.alt_m / 1000.0:.1f} km" if f.alt_m >= 1000 else f"{f.alt_m} m")
        vr_sym = "↑" if f.vrate_ms >= 1.5 else ("↓" if f.vrate_ms <= -1.5 else "")
        vr_col = M_MINT if f.vrate_ms >= 1.5 else (M_ORANGE if f.vrate_ms <= -1.5 else col)

        draw_text(draw, (rx0 + 14, 148), "Výška", size=11, color=M_TXT_MUTED)
        draw_text(draw, (rx1 - 12, 147), f"{vr_sym} {alt_str}".strip(), size=13, color=vr_col, weight="semibold", anchor="ra")

        draw_text(draw, (rx0 + 14, 169), "Rýchlosť", size=11, color=M_TXT_MUTED)
        draw_text(draw, (rx1 - 12, 168), f"{f.speed_kmh} km/h", size=13, color=M_TXT, weight="semibold", anchor="ra")

        draw_text(draw, (rx0 + 14, 190), "Smer / Vzd." if f.heading_source == "true_heading" else "Kurz / Vzd.", size=11, color=M_TXT_MUTED)
        course = "—" if f.heading is None else f"{f.heading:03d}°"
        draw_text(draw, (rx1 - 12, 189), f"{course}  •  {f.dist_km:.1f} km", size=12, color=M_ACCENT, weight="medium", anchor="ra")

    draw_text(draw, (rx0 + 44, 249), "Ďalšie", size=12, color=M_ACCENT, weight="semibold", anchor="mm")
    draw_text(draw, (rx0 + 140, 249), f"{int(range_km)} km", size=12, color=M_MINT, weight="semibold", anchor="mm")

    draw.line((17, 275, 33, 275), fill=(*M_SUN, 255), width=2)
    draw_text(draw, (37, 275), "Stopa 5 min", size=9, color=M_TXT_SUB, anchor="lm")
    for x in (100, 109):
        draw.line((x, 275, x+5, 275), fill=(*M_SUN, 255), width=2)
    draw_text(draw, (118, 275), "Predpoklad 2 min", size=9, color=M_TXT_SUB, anchor="lm")

    draw_modern_dock(canvas, VIEW_FLIGHTS, auto_cycle, hits, ctx_label=f"{int(range_km)} km", ctx_action="flight_range", ctx_color=M_MINT)
