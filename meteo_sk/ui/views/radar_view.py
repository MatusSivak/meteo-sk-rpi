"""Views 10, 11, 12: Modern Windy / Apple Weather-inspired Full-Bleed SHMU Radar & Satellite."""

from __future__ import annotations

import datetime
import math
import time

from PIL import Image, ImageDraw, ImageOps

from ...constants import (
    CONTENT_H,
    SCREEN_W,
    SLOVAKIA_EDGE,
    TOWNS,
    VIEW_RADAR_LOCAL,
    VIEW_RADAR_SK,
    VIEW_SATELLITE,
)
from ...services.lightning import nearest
from ...services.shmu import PRECIP_COLORS, shmu_src_x, shmu_src_y
from ...state import AppState
from ..charting import empty_chart, readable
from ..theme import (
    HitZone,
    M_ACCENT,
    M_AMBER,
    M_CORAL,
    M_MINT,
    M_ORANGE,
    M_PURPLE,
    M_TXT,
    M_TXT_SUB,
    draw_aa_circle,
    draw_glass_surface,
    draw_gradient_bar,
    draw_modern_dock,
    draw_text,
    draw_translucent_pill,
    make_ambient_bg,
)

MAP_W = SCREEN_W
MAP_H = CONTENT_H  # Full 480x284 edge-to-edge map!


def _project_shmu(src_x: float, src_y: float, cx_src: float, cy_src: float, zoom: float) -> tuple[float, float]:
    px = MAP_W * 0.5 + (src_x - cx_src) * zoom
    py = MAP_H * 0.5 + (src_y - cy_src) * zoom
    return px, py


def _composite_radar_echo(canvas: Image.Image, raw_rgba: Image.Image, cx_src: float, cy_src: float, zoom: float) -> None:
    half_w_src = (MAP_W * 0.5) / zoom
    half_h_src = (MAP_H * 0.5) / zoom
    sx0 = cx_src - half_w_src
    sy0 = cy_src - half_h_src
    inv_z = 1.0 / zoom
    layer = raw_rgba.transform(
        (MAP_W, MAP_H),
        Image.Transform.AFFINE,
        (inv_z, 0.0, sx0, 0.0, inv_z, sy0),
        resample=Image.Resampling.BILINEAR,
    )
    canvas.alpha_composite(layer, (0, 0))


def _precip_legend(canvas: Image.Image, x: int, y: int, scale: int = 1) -> None:
    """Discrete official SHMÚ hourly accumulation bands, in millimetres."""
    draw = ImageDraw.Draw(canvas)
    for i, color in enumerate(PRECIP_COLORS):
        left = x + i * 7 * scale
        draw.rectangle((left,y,left+7*scale-1,y+5*scale),fill=(*color,255))
    for i,label in ((0,"0,1"),(5,"5"),(10,"10"),(13,"25"),(16,"50"),(20,"110+")):
        draw_text(draw,(x+i*7*scale,y+10*scale),label,8*scale,M_TXT_SUB,"medium","mm")
    draw_text(draw,(x+177*scale,y+6*scale),"mm / 1h",9*scale,M_TXT_SUB,"semibold","mm")


def _radar_product_button(canvas, hits, precip, local):
    draw_glass_surface(canvas,(7,5,194,44),radius=10,fill=(10,14,24,220),
                       border=(255,255,255,45),shadow=False)
    d = ImageDraw.Draw(canvas)
    label = ("Úhrn zrážok 1h" if precip else ("Radar okolia" if local else "Radar SK"))
    draw_text(d,(15,15),label,13,M_TXT,"semibold","lm")
    alternate = "Odrazivosť" if precip else "Úhrn zrážok 1h"
    draw_text(d,(15,34),f"↔ {alternate}",10,M_MINT,"semibold","lm")
    draw_text(d,(187,15),"›",15,M_MINT,"bold","rm")
    hits.append(HitZone(7,5,194,44,"radar_product"))


def render_radar(canvas: Image.Image, state: AppState, hits: list[HitZone], local: bool = False) -> None:
    view_id = VIEW_RADAR_LOCAL if local else VIEW_RADAR_SK
    with state.lock:
        rd = state.radar
        precip = state.radar_product == "precip"
        frames = list(rd.precip_frames if precip else rd.frames)
        strikes_by_stamp = {f.stamp:f.strikes for f in rd.frames}
        f_idx = min(state.radar_frame_idx, len(frames) - 1) if frames else 0
        if frames and not state.radar_play and state.radar_selected_stamp is not None:
            f_idx = min(range(len(frames)), key=lambda i: abs(frames[i].stamp-state.radar_selected_stamp))
        playing = state.radar_play
        lightning = state.show_lightning
        rain_near = rd.rain_near
        err = rd.precip_error if precip else rd.error
        located = state.located
        home_lat, home_lon = state.home_lat, state.home_lon
        place = state.place_name
        fc_valid = state.forecast.valid
        fc_temp = state.forecast.temp
        auto_cycle = state.auto_cycle
        status_msg = state.status_msg

    has = bool(frames) and (not local or located)
    title = f"{place} {round(fc_temp):d}°" if (fc_valid and located) else ("Slovensko" if not located else place)

    canvas.paste(
        make_ambient_bg(
            "radar_map_bg",
            base=(10, 16, 28),
            glows=((240, 140, 260, (22, 46, 78), 75),),
        ),
        (0, 0),
    )

    if has:
        frame = frames[f_idx]
        newest = frames[0]
        stale = (time.time() - newest.stamp) > 1200 or bool(err)
        hhmm = datetime.datetime.fromtimestamp(frame.stamp).strftime("%H:%M")
        step = len(frames) - f_idx

        cx_src = shmu_src_x(home_lon if local else 19.65)
        cy_src = shmu_src_y(home_lat if local else 48.72)
        zoom = 1.82 if local else 0.94

        # Render 2x AA Slovakia land polygon & border
        s = 2
        poly_hi = [
            (
                _project_shmu(shmu_src_x(lon_m * 0.001), shmu_src_y(40.0 + lat_m * 0.001), cx_src, cy_src, zoom)[0] * s,
                _project_shmu(shmu_src_x(lon_m * 0.001), shmu_src_y(40.0 + lat_m * 0.001), cx_src, cy_src, zoom)[1] * s,
            )
            for lon_m, lat_m in SLOVAKIA_EDGE
        ]
        land_hi = Image.new("RGBA", (MAP_W * s, MAP_H * s), (0, 0, 0, 0))
        ImageDraw.Draw(land_hi).polygon(poly_hi, fill=(24, 42, 66, 215))
        canvas.alpha_composite(land_hi.resize((MAP_W, MAP_H), Image.Resampling.LANCZOS), (0, 0))

        # Smooth SHMU precipitation echoes
        if frame.raw_png is not None:
            _composite_radar_echo(canvas, frame.raw_png, cx_src, cy_src, zoom)

        # Crisp 2x AA Slovakia outline on top of echoes
        edge_hi = Image.new("RGBA", (MAP_W * s, MAP_H * s), (0, 0, 0, 0))
        ImageDraw.Draw(edge_hi).line(poly_hi, fill=(192, 224, 248, 210), width=3)
        canvas.alpha_composite(edge_hi.resize((MAP_W, MAP_H), Image.Resampling.LANCZOS), (0, 0))

        # Smooth 25 / 50 km distance rings on local view
        hx_m, hy_m = _project_shmu(shmu_src_x(home_lon), shmu_src_y(home_lat), cx_src, cy_src, zoom) if located else (-999, -999)
        if local and located:
            km_per_px = 111.32 * math.cos(math.radians(home_lat)) * (23.79 - 13.6) / (800.0 * zoom)
            for km in (25, 50):
                rr = int(round(km / km_per_px))
                draw_aa_circle(canvas, int(round(hx_m)), int(round(hy_m)), rr, outline=(146, 210, 255, 115), outline_w=1)
                draw_text(ImageDraw.Draw(canvas), (int(hx_m + rr * 0.72), int(hy_m - rr * 0.72)), f"{km} km", size=9, color=(184, 224, 255), weight="semibold")

        # Towns (clean shadow labels, avoiding floating HUD corners)
        draw = ImageDraw.Draw(canvas)
        placed: list[tuple[int, int]] = []
        town_list = TOWNS if local else TOWNS[:16]
        for code, tlat, tlon in town_list:
            tx, ty = _project_shmu(shmu_src_x(tlon), shmu_src_y(tlat), cx_src, cy_src, zoom)
            ix, iy = int(round(tx)), int(round(ty))
            if not (18 <= ix <= MAP_W - 18 and 46 <= iy <= MAP_H - 36):
                continue
            if abs(ix - hx_m) < 24 and abs(iy - hy_m) < 18:
                continue
            if any(abs(ix - px) < 28 and abs(iy - py) < 18 for px, py in placed):
                continue
            placed.append((ix, iy))
            draw_aa_circle(canvas, ix, iy, 2, fill=(246, 248, 252, 230))
            draw = ImageDraw.Draw(canvas)
            draw_text(draw, (ix + 1, iy - 10), code, size=9, color=(6, 10, 18, 200), weight="semibold", anchor="mm")
            draw_text(draw, (ix, iy - 11), code, size=9, color=(236, 244, 255), weight="semibold", anchor="mm")

        # LINET locations belong to this exact historical CMAX frame.
        points = strikes_by_stamp.get(frame.stamp) if precip else frame.strikes
        text = "Blesky vypnuté"
        color = M_TXT_SUB
        if lightning:
            if points is None:
                text = "Blesky • bez dát"
            else:
                km = nearest(points, home_lat, home_lon) if located else None
                text = "Blesky • bez záznamu" if not points else "Blesky • SHMÚ"
                if km is not None:
                    text = f"Blesky • cca {round(km)} km"
                color = M_AMBER if points else M_MINT
                cells = set()
                for lon, lat in points:
                    x, y = map(round, _project_shmu(shmu_src_x(lon), shmu_src_y(lat), cx_src, cy_src, zoom))
                    cell = (x // 9, y // 12)
                    if cell in cells or not (4 <= x < 476 and 6 <= y < MAP_H - 6):
                        continue
                    cells.add(cell)
                    bolt = [
                        (x + 1, y - 7),
                        (x - 5, y + 1),
                        (x - 1, y + 1),
                        (x - 3, y + 7),
                        (x + 5, y - 2),
                        (x + 1, y - 2),
                        (x + 3, y - 7),
                    ]
                    draw.line(bolt + [bolt[0]], fill=(41, 26, 4), width=3)
                    draw.polygon(bolt, fill=(255, 225, 60))

        # Glowing home pin
        if located:
            ix, iy = int(round(hx_m)), int(round(hy_m))
            if 8 <= ix < MAP_W - 8 and 36 <= iy < MAP_H - 28:
                draw_aa_circle(canvas, ix, iy, 6, fill=(*M_CORAL, 255), outline=(255, 255, 255, 250), outline_w=2, glow=(*M_CORAL, 120))

        portal_map = canvas.info.get("portal_map", False)
        # Title toggles the radar product; preserve local/SK navigation and timeline.
        hits.append(HitZone(0, 0, SCREEN_W, MAP_H, "radar_toggle_play"))
        if not portal_map:
            _radar_product_button(canvas,hits,precip,local)
            if stale:
                detail = "Neaktuálne"
            elif rain_near and local and not precip:
                detail = "Zrážky v okolí"
            else:
                detail = title
            # Status below timeline, not a second touch target.
            d = ImageDraw.Draw(canvas)
            readable(d, detail, 15, 54, 170, 10, M_AMBER if stale or (rain_near and local and not precip) else M_TXT_SUB)

        draw_glass_surface(canvas, (10, MAP_H - 34, 218, MAP_H - 8), radius=12, fill=(10, 14, 24, 178), border=(255, 255, 255, 28), shadow=False)
        if precip:
            _precip_legend(canvas, 20, MAP_H-29)
        else:
            draw_gradient_bar(canvas, 20, MAP_H - 24, 152, MAP_H - 18,
                [(0.0, (0, 148, 255)), (0.25, M_MINT), (0.5, (238, 242, 42)), (0.75, M_ORANGE), (0.9, M_CORAL), (1.0, M_PURPLE)], radius=3)
            draw_text(ImageDraw.Draw(canvas),(160,MAP_H-21),"10–60 dBZ",9,M_TXT_SUB,"medium","lm")

        draw_glass_surface(canvas,(225,MAP_H-34,470,MAP_H-8),radius=12,fill=(10,14,24,217),border=(*color,125),shadow=False)
        draw = ImageDraw.Draw(canvas)
        draw_text(draw,(345,MAP_H-21),text,12,color,"semibold","mm")
        if not portal_map:
            draw_text(draw, (453, MAP_H - 21), "✓" if lightning else "+", 14, color, "bold", "mm")
        hits.append(HitZone(222,MAP_H-43,479,MAP_H-1,"lightning"))

        if portal_map:
            return
        # Oldest -> newest. Every real frame is a tap target; tapping pauses animation.
        count = len(frames)
        left, right = 200, 476
        for column, idx in enumerate(range(count - 1, -1, -1)):
            x0 = left + column * (right-left)//count
            x1 = left + (column+1)*(right-left)//count
            selected = idx == f_idx
            color = M_MINT if playing else M_AMBER
            draw_glass_surface(canvas, (x0, 5, x1-2, 44), radius=8,
                               fill=(*color, 65) if selected else (10, 14, 24, 205),
                               border=(*color, 175) if selected else (255,255,255,40), shadow=False)
            d = ImageDraw.Draw(canvas)
            label = datetime.datetime.fromtimestamp(frames[idx].stamp).strftime("%H:%M")
            draw_text(d, ((x0+x1)//2, 21), label, 11, M_TXT, "semibold", "mm")
            if selected:
                d.rounded_rectangle((x0+6, 33, x1-8, 36), radius=1, fill=color)
            hits.append(HitZone(x0, 0, x1-1, 47, "radar_frame", frames[idx].stamp))
    else:
        name = "Úhrn zrážok 1h" if precip else "Radar SHMÚ"
        empty_chart(canvas, f"{name}: bez dát" if err else f"Načítavam {name}…",
                    err or ("Čakám na polohu" if local and not located else status_msg), bool(err))
        if not canvas.info.get("portal_map", False):
            _radar_product_button(canvas,hits,precip,local)

    draw_modern_dock(canvas, view_id, auto_cycle, hits, ctx_label="Pauza" if playing else "Prehrať", ctx_action="radar_toggle_play", ctx_color=M_MINT if playing else M_AMBER)


# -------------------- VIEW 12: EUMETSAT DRUŽICA -----------------------------

def render_satellite(canvas: Image.Image, state: AppState, hits: list[HitZone]) -> None:
    with state.lock:
        rd = state.radar
        sat_img = rd.satellite_img.copy() if rd.satellite_img is not None else None
        sat_at = rd.satellite_at
        err = rd.satellite_error
        auto_cycle = state.auto_cycle
        status_msg = state.status_msg

    if sat_img is not None and sat_at > 0:
        fitted = ImageOps.fit(sat_img.convert("RGBA"), (SCREEN_W, CONTENT_H), method=Image.Resampling.LANCZOS)
        canvas.paste(fitted, (0, 0))
        stale = (time.time() - sat_at) > 5400
        hhmm = datetime.datetime.fromtimestamp(sat_at).strftime("%H:%M")

        draw_glass_surface(canvas, (12, 12, 206, 44), radius=14, fill=(10, 14, 24, 178), border=(255, 255, 255, 34), shadow=True)
        draw = ImageDraw.Draw(canvas)
        draw_text(draw, (24, 28), f"Meteosat  •  {hhmm}", size=13, color=M_AMBER if stale else M_TXT, weight="semibold", anchor="lm")
        if stale:
            draw_glass_surface(canvas, (394, 12, 468, 44), radius=14, fill=(*M_AMBER, 44), border=(*M_AMBER, 110), shadow=False)
            draw = ImageDraw.Draw(canvas)
            draw_text(draw, (431, 28), "Staré", size=12, color=M_AMBER, weight="semibold", anchor="mm")
    else:
        canvas.paste(make_ambient_bg("sat_bg", base=(10, 16, 28), glows=((240, 130, 210, (36, 94, 168), 68),)), (0, 0))
        empty_chart(canvas, "Družica nie je dostupná" if err else "Načítavam družicu EUMETSAT…",
                    err or status_msg, bool(err))

    draw_modern_dock(canvas, VIEW_SATELLITE, auto_cycle, hits, ctx_label="Obnoviť", ctx_action="refresh", ctx_color=M_ACCENT)


def render_portal_radar(state: AppState, index: int, lightning: bool, local: bool, scale: int, product: str = "cmax") -> Image.Image:
    """Render the raw radar product with genuinely higher-resolution map
    geometry, town labels and markers. The meteorological source stays 800x550."""
    scale = max(1, min(3, int(scale)))
    w, h = MAP_W * scale, MAP_H * scale
    with state.lock:
        precip = product == "precip"
        frames = list(state.radar.precip_frames if precip else state.radar.frames)
        strikes_by_stamp = {f.stamp:f.strikes for f in state.radar.frames}
        located = state.located
        lat, lon = state.home_lat, state.home_lon
    canvas = Image.new("RGBA", (w, h), (10,16,28,255))
    if not frames or (local and not located):
        draw_text(ImageDraw.Draw(canvas), (w//2,h//2), ("Úhrn zrážok 1h: bez dát" if precip else "Radar SHMÚ nie je dostupný"), 15*scale, M_TXT_SUB, "medium", "mm")
        return canvas
    frame = frames[min(max(0,index),len(frames)-1)]
    cx, cy = shmu_src_x(lon if local else 19.65), shmu_src_y(lat if local else 48.72)
    zoom = (1.82 if local else .94) * scale
    def project(x,y):return w/2+(x-cx)*zoom,h/2+(y-cy)*zoom
    def coords(lat,lon):return project(shmu_src_x(lon),shmu_src_y(lat))
    poly=[coords(40+la*.001,lo*.001) for lo,la in SLOVAKIA_EDGE]
    d=ImageDraw.Draw(canvas)
    d.polygon(poly,fill=(24,42,66,255))
    if frame.raw_png is not None:
        layer=frame.raw_png.transform((w,h),Image.Transform.AFFINE,
            (1/zoom,0,cx-w/(2*zoom),0,1/zoom,cy-h/(2*zoom)),resample=Image.Resampling.BILINEAR)
        canvas.alpha_composite(layer)
    d=ImageDraw.Draw(canvas)
    d.line(poly,fill=(192,224,248,255),width=max(2,scale*2),joint="curve")
    hx,hy=coords(lat,lon) if located else (-9999,-9999)
    if local and located:
        km_per_px=111.32*math.cos(math.radians(lat))*(23.79-13.6)/(800.0*zoom)
        for km in (25,50):
            rr=km/km_per_px
            d.ellipse((hx-rr,hy-rr,hx+rr,hy+rr),outline=(116,171,210,255),width=scale)
            draw_text(d,(hx+rr*.72,hy-rr*.72),f"{km} km",9*scale,(184,224,255),"semibold")
    placed=[]
    for code,tlat,tlon in (TOWNS if local else TOWNS[:16]):
        x,y=coords(tlat,tlon)
        if not (18*scale<=x<w-18*scale and 16*scale<=y<h-25*scale):continue
        if abs(x-hx)<24*scale and abs(y-hy)<18*scale:continue
        if any(abs(x-px)<38*scale and abs(y-py)<18*scale for px,py in placed):continue
        placed.append((x,y))
        r=2*scale;d.ellipse((x-r,y-r,x+r,y+r),fill=(246,248,252,255))
        draw_text(d,(x+scale,y-10*scale),code,9*scale,(6,10,18),"semibold","mm")
        draw_text(d,(x,y-11*scale),code,9*scale,(236,244,255),"semibold","mm")
    points = strikes_by_stamp.get(frame.stamp) if precip else frame.strikes
    if lightning and points is not None:
        cells=set()
        for lo,la in points:
            x,y=coords(la,lo)
            cell=(int(x/(9*scale)),int(y/(12*scale)))
            if cell in cells or not (4*scale<=x<w-4*scale and 6*scale<=y<h-6*scale):continue
            cells.add(cell)
            bolt=[(x+dx*scale,y+dy*scale) for dx,dy in [(1,-7),(-5,1),(-1,1),(-3,7),(5,-2),(1,-2)]]
            d.polygon(bolt,fill=(255,225,60),outline=(41,26,4),width=scale)
    if located and 0<=hx<w and 0<=hy<h:
        r=6*scale;d.ellipse((hx-r,hy-r,hx+r,hy+r),fill=M_CORAL,outline=(255,255,255),width=2*scale)
    # Clean legend; the web UI already owns timeline, freshness and controls.
    if precip:
        d.rounded_rectangle((10*scale,h-30*scale,218*scale,h-8*scale),radius=6*scale,fill=(12,20,35,255))
        _precip_legend(canvas,20*scale,h-25*scale,scale)
    else:
        d.rounded_rectangle((10*scale,h-28*scale,188*scale,h-8*scale),radius=6*scale,fill=(12,20,35,255))
        gradient=[(0,(0,148,255)),(.25,M_MINT),(.5,(238,242,42)),(.75,M_ORANGE),(1,M_CORAL)]
        draw_gradient_bar(canvas,16*scale,h-21*scale,128*scale,h-15*scale,gradient,radius=2*scale)
        draw_text(ImageDraw.Draw(canvas),(134*scale,h-18*scale),"10–60 dBZ",9*scale,M_TXT_SUB,"medium","lm")
    return canvas
