"""Main 480x320 RGBA UI renderer, iOS/CarPlay-style paged App Launcher, and touch/gesture controller."""

from __future__ import annotations

import datetime
from pathlib import Path
import time

from PIL import Image, ImageDraw

from ..config import DisplayConfig, merge
from ..constants import (
    DEFAULT_ORDER, app_pages, favorite_views, VIEW_ORBIT, VIEW_FUEL, VIEW_FRAME,
    VIEW_HOME, VIEW_BGG, VIEW_CHESS, VIEW_SOKOBAN, VIEW_TIMELAPSE, VIEW_LAN, VIEW_COMICS, VIEW_TV, VIEW_PARKING, VIEW_HASHI, VIEW_NONOGRAM, VIEW_INBOX, VIEW_TRAFFIC, VIEW_RELEASES, VIEW_TONIGHT,
    SCREEN_H,
    SCREEN_W,
    VIEW_AIR,
    VIEW_CALENDAR,
    VIEW_CAMERA,
    VIEW_CLOCK,
    VIEW_COUNT,
    VIEW_DAILY,
    VIEW_FLIGHTS,
    VIEW_HOURLY,
    VIEW_NAMES,
    VIEW_PRINTER_CAM,
    VIEW_RADAR_LOCAL,
    VIEW_RADAR_SK,
    VIEW_SATELLITE,
    VIEW_SPOTIFY,
    VIEW_TAPO,
    VIEW_MEDIA,
    VIEW_INTERNET,
    VIEW_WASTE,
    VIEW_WEATHER,
)
from ..hardware.touch import TouchEvent
from ..services.flights import get_cached_route
from ..services.flight_photos import request as request_flight_photo
from ..services.waste import rebuild_waste_offline
from ..state import AppState
from ..presentation import view_freshness
from .theme import (
    HitZone,
    M_ACCENT,
    M_AMBER,
    M_CORAL,
    M_MINT,
    M_ORANGE,
    M_PURPLE,
    M_SPT,
    M_SUN,
    M_TEAL,
    M_TXT,
    M_TXT_SUB,
    draw_aa_circle,
    draw_bin_icon,
    draw_flight_jet,
    draw_glass_surface,
    draw_power_icon,
    draw_spotify_logo,
    draw_text,
    draw_weather_icon,
    make_ambient_bg,
)
from .views.calendar_view import render_calendar
from .views.ihrysko_view import render_ihrysko
from .views.chess_view import render_chess
from .views.sokoban_view import render_sokoban
from .views.parking_view import render_parking
from .views.nonogram_view import render_nonogram
from .views.timelapse_view import render_timelapse
from .views.lan_view import render_lan
from .views.comics_view import render_comics
from .views.tv_view import render_tv
from .views.hashi_view import render_hashi
from ..services.boardgames import request as request_bgg
from .views.camera_view import render_camera, render_printer_camera
from .views.clock_view import render_clock
from .views.flight_view import render_flights
from .views.frame_view import render_frame
from ..services.frame import STORAGE_ERRORS
from .views.radar_view import render_radar, render_satellite
from .views.spotify_view import render_spotify
from .views.tapo_view import render_tapo
from .views.internet_view import render_internet
from .views.dashboard import render_home, render_inbox, render_list, draw_badge
from .views.fuel_view import render_fuel
from .views.orbit_view import render_orbit
from .views.media_view import render_media
from .views.waste_view import render_waste
from .views.weather_view import (
    render_air_quality,
    render_weather_daily,
    render_weather_hourly,
    render_weather_now,
)

_APP_ACCENTS = [
    M_ACCENT,  # 0 Kamera
    M_ORANGE,  # 1 3D Tlač (Xiaomi C100)
    M_SUN,     # 2 Hodiny
    M_CORAL,   # 3 Kalendár (Google Calendar 7d)
    M_TEAL,    # 4 Lety
    M_MINT,    # 5 Tapo
    M_SPT,     # 6 Spotify
    M_AMBER,   # 7 Odpad
    M_ACCENT,  # 8 Počasie
    M_TEAL,    # 9 12 hodín
    M_ORANGE,  # 10 5 dní
    M_MINT,    # 11 Ovzdušie
    M_ACCENT,  # 12 Radar SK
    M_TEAL,    # 13 Radar okolia
    M_PURPLE,  # 14 Družica
    M_PURPLE,  # 15 Filmy a seriály
    M_MINT, M_ACCENT, M_ORANGE,
    M_MINT, M_CORAL, M_ACCENT, M_PURPLE, M_MINT, M_TEAL, M_AMBER, M_MINT, M_AMBER, M_ORANGE, M_TEAL, M_CORAL, M_PURPLE, M_CORAL, M_TEAL, M_MINT,
]


def _draw_app_icon(canvas: Image.Image, vid: int, cx: int, cy: int, col: tuple[int, int, int]) -> None:
    """Clean modern squircle mini-icon for each tile in the paged App Launcher."""
    draw_glass_surface(canvas, (cx - 15, cy - 15, cx + 15, cy + 15), radius=9, fill=(*col, 42), border=(*col, 95), shadow=False)
    d = ImageDraw.Draw(canvas)
    if vid == VIEW_CAMERA:  # Kamera
        draw_aa_circle(canvas, cx, cy, 7, outline=(*col, 240), outline_w=2)
        draw_aa_circle(canvas, cx, cy, 3, fill=(*col, 255))
    elif vid == VIEW_PRINTER_CAM:  # 3D Tlač (gantry + nozzle)
        d.rounded_rectangle((cx - 8, cy - 7, cx + 8, cy + 7), radius=2, outline=(*col, 245), width=2)
        d.line((cx - 8, cy - 2, cx + 8, cy - 2), fill=(*col, 230), width=1)
        d.polygon([(cx - 3, cy - 2), (cx + 3, cy - 2), (cx, cy + 3)], fill=(*M_TXT, 250))
        d.line((cx - 5, cy + 5, cx + 5, cy + 5), fill=(*M_AMBER, 240), width=1)
    elif vid == VIEW_CLOCK:  # Hodiny
        draw_aa_circle(canvas, cx, cy, 8, outline=(*col, 240), outline_w=2)
        d = ImageDraw.Draw(canvas)
        d.line((cx, cy, cx, cy - 5), fill=(*M_TXT, 255), width=2)
        d.line((cx, cy, cx + 4, cy + 2), fill=(*col, 255), width=2)
    elif vid == VIEW_CALENDAR:  # Kalendár (page + red top bar + day number)
        d.rounded_rectangle((cx - 8, cy - 7, cx + 8, cy + 8), radius=3, outline=(*col, 245), width=2)
        d.rectangle((cx - 7, cy - 6, cx + 7, cy - 2), fill=(*col, 225))
        draw_text(d, (cx, cy + 3), str(datetime.datetime.now().day), size=9, color=M_TXT, weight="bold", anchor="mm")
    elif vid == VIEW_FLIGHTS:  # Lety
        draw_flight_jet(canvas, cx, cy, 42, col, scale=0.85)
    elif vid == VIEW_TAPO:  # Tapo
        draw_power_icon(canvas, cx, cy, 7, col, width=2)
    elif vid == VIEW_SPOTIFY:  # Spotify
        draw_spotify_logo(canvas, cx, cy, 9, M_SPT)
    elif vid == VIEW_WASTE:  # Odpad
        draw_bin_icon(canvas, cx, cy, 1, size=22)
    elif vid == VIEW_WEATHER:  # Počasie
        draw_weather_icon(canvas, cx, cy, 2, True, size=24)
    elif vid == VIEW_HOURLY:  # 12h chart
        d.line([(cx - 8, cy + 4), (cx - 3, cy - 3), (cx + 2, cy + 1), (cx + 8, cy - 5)], fill=(*col, 255), width=2)
    elif vid == VIEW_DAILY:  # 5 days bars
        for i, (x0, x1) in enumerate(((-7, 5), (-4, 8), (-8, 3))):
            y = cy - 5 + i * 5
            d.rounded_rectangle((cx + x0, y, cx + x1, y + 3), radius=1, fill=(*col, 240))
    elif vid == VIEW_AIR:  # AQI arc
        d.arc((cx - 8, cy - 8, cx + 8, cy + 8), start=140, end=400, fill=(*col, 250), width=3)
    elif vid in (VIEW_RADAR_SK, VIEW_RADAR_LOCAL):  # Radar rings
        draw_aa_circle(canvas, cx, cy, 8, outline=(*col, 210), outline_w=1)
        draw_aa_circle(canvas, cx, cy, 4, outline=(*col, 240), outline_w=1)
        draw_aa_circle(canvas, cx, cy, 2, fill=(*M_TXT, 255))
    elif vid == VIEW_SATELLITE:  # Satellite
        draw_aa_circle(canvas, cx, cy, 7, fill=(*col, 150), outline=(255, 255, 255, 200), outline_w=1)
    elif vid == VIEW_INTERNET:
        d.arc((cx-9,cy-7,cx+9,cy+11),180,360,fill=col,width=2)
        d.line((cx,cy+3,cx+5,cy-3),fill=M_TXT,width=2)
        d.ellipse((cx-2,cy+1,cx+2,cy+5),fill=col)
    elif vid == VIEW_ORBIT:
        d.ellipse((cx-6,cy-6,cx+6,cy+6),fill=col)
        d.ellipse((cx-11,cy-3,cx+11,cy+3),outline=M_TXT)
        d.ellipse((cx+6,cy-10,cx+9,cy-7),fill=M_TXT)
    elif vid == VIEW_FUEL:
        d.rounded_rectangle((cx-8,cy-9,cx+2,cy+7),radius=2,outline=col,width=2)
        d.rectangle((cx-5,cy-6,cx-1,cy-3),fill=M_TXT)
        d.line([(cx+2,cy),(cx+5,cy),(cx+5,cy+5),(cx+8,cy+5),(cx+8,cy-5),(cx+5,cy-8)],fill=col,width=2)
    elif vid == VIEW_MEDIA:
        d.rounded_rectangle((cx - 9, cy - 7, cx + 9, cy + 7), radius=3, outline=col, width=2)
        d.polygon([(cx - 2, cy - 4), (cx - 2, cy + 4), (cx + 4, cy)], fill=col)
    elif vid == VIEW_HOME:
        d.line([(cx - 10, cy), (cx, cy - 9), (cx + 10, cy)], fill=col, width=2)
        d.line([(cx - 7, cy - 1), (cx - 7, cy + 7), (cx + 7, cy + 7), (cx + 7, cy - 1)], fill=col, width=2)
        d.rectangle((cx - 2, cy + 2, cx + 2, cy + 7), fill=M_TXT)
    elif vid == VIEW_INBOX:
        d.arc((cx - 6, cy - 8, cx + 6, cy + 4), 180, 360, fill=col, width=2)
        d.line([(cx - 5, cy - 2), (cx - 8, cy + 5), (cx + 8, cy + 5), (cx + 5, cy - 2)], fill=col, width=2)
        d.ellipse((cx - 2, cy + 7, cx + 2, cy + 9), fill=M_TXT)
    elif vid == VIEW_TRAFFIC:
        d.line([(cx - 8, cy + 8), (cx - 4, cy - 8)], fill=col, width=2)
        d.line([(cx + 8, cy + 8), (cx + 4, cy - 8)], fill=col, width=2)
        for offset in (-7, 0, 6):
            d.line((cx, cy + offset, cx, cy + offset + 3), fill=M_TXT, width=2)
    elif vid == VIEW_FRAME:
        d.rounded_rectangle((cx-11,cy-9,cx+11,cy+9),radius=4,outline=col,width=2)
        d.ellipse((cx+2,cy-5,cx+5,cy-2),fill=M_TXT)
        d.line([(cx-8,cy+5),(cx-3,cy-2),(cx+1,cy+3),(cx+4,cy),(cx+8,cy+5)],fill=col,width=2)
    elif vid == VIEW_TONIGHT:
        d.rounded_rectangle((cx-11,cy-8,cx+11,cy+7),radius=4,outline=col,width=2)
        d.polygon([(cx-3,cy-4),(cx+4,cy),(cx-3,cy+4)],fill=col)
        d.line((cx-5,cy+10,cx+5,cy+10),fill=col,width=2)
    elif vid == VIEW_RELEASES:
        d.rounded_rectangle((cx - 9, cy - 4, cx + 9, cy + 8), radius=2, outline=col, width=2)
        d.line((cx - 9, cy - 6, cx + 8, cy - 10), fill=col, width=3)
        for offset in (-6, 0, 6):
            d.line((cx + offset - 2, cy, cx + offset, cy - 3), fill=M_TXT, width=1)
    elif vid == VIEW_HASHI:
        d.line((cx-6,cy-5,cx+6,cy-5),fill=col,width=2)
        d.line((cx-6,cy-5,cx-6,cy+6),fill=col,width=2)
        for x,y in ((cx-6,cy-5),(cx+6,cy-5),(cx-6,cy+6)):
            d.ellipse((x-3,y-3,x+3,y+3),outline=col,fill=(18,30,42),width=2)
    elif vid == VIEW_TV:
        d.rounded_rectangle((cx-10,cy-7,cx+10,cy+6),radius=3,outline=col,width=2)
        d.line((cx-6,cy+9,cx+6,cy+9),fill=col,width=2)
        d.polygon([(cx-3,cy-4),(cx+4,cy),(cx-3,cy+4)],fill=col)
    elif vid == VIEW_COMICS:
        d.rounded_rectangle((cx-10,cy-8,cx+10,cy+5),radius=4,outline=col,width=2)
        d.line((cx-4,cy+5,cx-7,cy+10,cx+1,cy+5),fill=col,width=2)
        d.line((cx-5,cy-2,cx+5,cy-2),fill=col,width=2)
    elif vid == VIEW_LAN:
        d.arc((cx-10,cy-8,cx+10,cy+12),220,320,fill=col,width=2)
        d.arc((cx-6,cy-3,cx+6,cy+9),220,320,fill=col,width=2)
        d.ellipse((cx-2,cy+4,cx+2,cy+8),fill=col)
    elif vid == VIEW_TIMELAPSE:
        d.rounded_rectangle((cx-10,cy-8,cx+10,cy+8),radius=3,outline=col,width=2)
        d.polygon([(cx-3,cy-5),(cx+5,cy),(cx-3,cy+5)],fill=col)
    elif vid == VIEW_PARKING:
        d.rounded_rectangle((cx-10,cy-5,cx+10,cy+5),radius=3,outline=col,width=2)
        d.rectangle((cx-6,cy-3,cx-3,cy+3),fill=col)
        d.rectangle((cx+3,cy-3,cx+6,cy+3),fill=col)
    elif vid == VIEW_NONOGRAM:
        for i in range(3):
            for j in range(3):
                x,y=cx-10+j*7,cy-10+i*7
                d.rectangle((x,y,x+5,y+5),outline=col,fill=col if i==1 or j==1 else None)
    elif vid == VIEW_SOKOBAN:
        d.rounded_rectangle((cx-9,cy-9,cx+9,cy+9),radius=3,outline=col,width=2)
        d.line((cx-8,cy-8,cx+8,cy+8),fill=col,width=2)
        d.line((cx+8,cy-8,cx-8,cy+8),fill=col,width=2)
    elif vid == VIEW_CHESS:
        d.line((cx,cy-9,cx,cy+4),fill=col,width=3)
        d.line((cx-5,cy-6,cx+5,cy-6),fill=col,width=3)
        d.rounded_rectangle((cx-6,cy+2,cx+6,cy+7),radius=2,fill=col)
        d.line((cx-8,cy+9,cx+8,cy+9),fill=col,width=2)
    elif vid == VIEW_BGG:
        d.rounded_rectangle((cx-8,cy-8,cx+8,cy+8),radius=4,outline=col,width=2)
        for dx,dy in ((-4,-4),(0,0),(4,4)):
            d.ellipse((cx+dx-1,cy+dy-1,cx+dx+1,cy+dy+1),fill=col)
    elif vid == 101:  # Refresh
        d.arc((cx - 7, cy - 7, cx + 7, cy + 7), start=30, end=315, fill=(*col, 245), width=2)
    elif vid == 102:  # Close
        d.line((cx - 5, cy - 5, cx + 5, cy + 5), fill=(*col, 250), width=2)
        d.line((cx + 5, cy - 5, cx - 5, cy + 5), fill=(*col, 250), width=2)


def _menu_view(order, view):
    # The clock detail shares its parent’s position for swipes and the launcher.
    return VIEW_HOME if view == VIEW_CLOCK and view not in order else view


def _app_page(order, view):
    target = _menu_view(order, view)
    return next(i for i, (_, items) in enumerate(app_pages(order)) if target in items)


def _render_launcher(canvas: Image.Image, state: AppState, hits: list[HitZone], order, dim_enabled: bool, save_error: bool, favorites=()) -> None:
    canvas.paste(
        make_ambient_bg(
            "launcher_bg",
            base=(8, 12, 22),
            glows=(
                (120, 80, 220, (38, 88, 178), 80),
                (380, 250, 210, (32, 132, 118), 64),
            ),
        ),
        (0, 0),
    )

    with state.lock:
        cur_view = state.view_id
        auto_cycle = state.auto_cycle
        night_dim = state.night_dimmed

    pages = app_pages(order)
    page_count = len(pages)
    page = state.launcher_page % page_count
    dim_label = "Stmievanie " + ("Zap" if dim_enabled else "Vyp")
    controls = [
        (8, 118, "Neuložené" if save_error else dim_label,
         M_CORAL if save_error else M_MINT if dim_enabled else M_TXT_SUB, "toggle_dim"),
        (124, 201, "Auto Zap" if auto_cycle else "Auto Vyp", M_MINT if auto_cycle else M_TXT_SUB, "toggle_auto"),
        (318, 392, "↻ Obnoviť", M_AMBER, "refresh"),
        (398, 472, "× Zavrieť", M_CORAL, "close_launcher"),
    ]
    for left, right, label, color, action in controls:
        draw_glass_surface(canvas, (left, 5, right, 36), radius=12, fill=(*color, 32),
                           border=(*color, 95), shadow=False)
        draw_text(ImageDraw.Draw(canvas), ((left + right) // 2, 20), label, 12, color, "semibold", "mm")
        hits.append(HitZone(left - 2, 0, right + 2, 40, action))
    draw_text(ImageDraw.Draw(canvas), (259, 20), datetime.datetime.now().strftime("%H:%M"),
              16, M_AMBER if night_dim else M_TXT_SUB, "semibold", "mm")

    draw = ImageDraw.Draw(canvas)
    for i, (name, _) in enumerate(pages):
        left = 8 + 464 * i // page_count
        right = 8 + 464 * (i + 1) // page_count
        active = i == page
        color = M_MINT if active else M_TXT_SUB
        if active:
            draw_glass_surface(canvas, (left + 3, 43, right - 3, 87), radius=12,
                               fill=(*M_MINT, 25), border=(*M_MINT, 85), shadow=False)
        draw_text(draw, ((left + right) // 2, 65), "Počasie" if page_count>5 and name=="Počasie a obloha" else name, 12 if page_count>4 else 14, color, "semibold", "mm")
        draw.rounded_rectangle((left + 5, 85, right - 5, 87), 1,
                               fill=M_MINT if active else (48, 65, 81))
        hits.append(HitZone(left, 42, right - 1, 92, "launcher_tab", i))

    cols, rows = 4, 2
    pad_x, pad_y, gap = 12, 98, 8
    tw = (SCREEN_W - 2 * pad_x - (cols - 1) * gap) // cols
    th = (SCREEN_H - pad_y - 12 - (rows - 1) * gap) // rows

    _, tiles = pages[page]
    for idx, vid in enumerate(tiles):
        label, col = VIEW_NAMES[vid], _APP_ACCENTS[vid]
        r, c = divmod(idx, cols)
        x0 = pad_x + c * (tw + gap)
        y0 = pad_y + r * (th + gap)
        x1, y1 = x0 + tw, y0 + th
        is_cur = vid == _menu_view(order, cur_view)
        fill = (*col, 38) if is_cur else (255, 255, 255, 22)
        bord = (*col, 155) if is_cur else (255, 255, 255, 42)
        draw_glass_surface(canvas, (x0, y0, x1, y1), radius=14, fill=fill, border=bord, shadow=False)
        _draw_app_icon(canvas, vid, (x0 + x1) // 2, y0 + 36, col)
        draw = ImageDraw.Draw(canvas)
        draw_text(draw, ((x0 + x1) // 2, y1 - 26), label, size=13, color=M_TXT, weight="semibold" if is_cur else "medium", anchor="mm")
        hits.append(HitZone(x0, y0, x1, y1, "goto", vid))
        if vid in favorites:
            draw_text(draw, (x0 + 13, y0 + 14), "★", 13, M_AMBER, "semibold", "mm")
        if vid == VIEW_INBOX:
            draw_badge(canvas, x1 - 15, y0 + 15, state.notices)


class UIController:
    """Renders the active view onto a 480x320 RGBA canvas and dispatches touch/gesture actions."""

    def __init__(self, cfg: DisplayConfig, state: AppState, config_path: Path | None = None):
        self.cfg = cfg
        self.config_path = config_path
        self.dim_save_error_until = 0.0
        self.order = cfg.views or DEFAULT_ORDER
        self.favorites = favorite_views(self.order, cfg.favorites)
        self.cycle = [v for v in self.order if v not in (VIEW_CAMERA, VIEW_PRINTER_CAM, VIEW_FRAME)] or self.order
        if _menu_view(self.order, state.view_id) not in self.order:
            state.view_id = self.order[0]
        state.launcher_page = _app_page(self.order,state.view_id)
        state.dynamic_home = cfg.dynamic_home
        if cfg.start_apps:
            state.launcher_open = True
        self.state = state
        self.hits: list[HitZone] = []
        self._published_controls = None
        self._plug_targets = ()

    def render(self) -> Image.Image:
        canvas = Image.new("RGBA", (SCREEN_W, SCREEN_H), (10, 14, 24, 255))
        hits: list[HitZone] = []
        canvas.info["navigation_order"] = self.order

        with self.state.lock:
            launcher = self.state.launcher_open
            vid = self.state.view_id % VIEW_COUNT
            canvas.info["freshness"] = view_freshness(self.state, vid) if vid != VIEW_HOME else None

        if launcher:
            _render_launcher(canvas, self.state, hits, self.order, self.cfg.auto_night_dim,
                             self.dim_save_error_until > time.monotonic(), self.favorites)
        elif vid == VIEW_HASHI:
            render_hashi(canvas,self.state,hits)
        elif vid == VIEW_TV:
            render_tv(canvas,self.state,hits)
        elif vid == VIEW_COMICS:
            render_comics(canvas,self.state,hits)
        elif vid == VIEW_LAN:
            render_lan(canvas,self.state,hits)
        elif vid == VIEW_TIMELAPSE:
            render_timelapse(canvas,self.state,hits)
        elif vid == VIEW_PARKING:
            render_parking(canvas,self.state,hits)
        elif vid == VIEW_NONOGRAM:
            render_nonogram(canvas,self.state,hits)
        elif vid == VIEW_SOKOBAN:
            render_sokoban(canvas,self.state,hits)
        elif vid == VIEW_CHESS:
            render_chess(canvas,self.state,hits)
        elif vid == VIEW_BGG:
            render_ihrysko(canvas,self.state,hits)
        elif vid == VIEW_FRAME:
            render_frame(canvas,self.state,hits)
        elif vid == VIEW_HOME:
            render_home(canvas, self.state, hits, self.favorites, _draw_app_icon, _APP_ACCENTS)
        elif vid == VIEW_INBOX:
            render_inbox(canvas, self.state, hits)
        elif vid in (VIEW_TRAFFIC, VIEW_RELEASES, VIEW_TONIGHT):
            render_list(canvas, self.state, hits, vid)
        elif vid == VIEW_CAMERA:
            render_camera(canvas, self.state, hits)
        elif vid == VIEW_PRINTER_CAM:
            render_printer_camera(canvas, self.state, hits)
        elif vid == VIEW_CLOCK:
            render_clock(canvas, self.state, hits)
        elif vid == VIEW_CALENDAR:
            render_calendar(canvas, self.state, hits)
        elif vid == VIEW_FLIGHTS:
            render_flights(canvas, self.state, hits)
        elif vid == VIEW_ORBIT:
            render_orbit(canvas, self.state, hits)
        elif vid == VIEW_FUEL:
            render_fuel(canvas, self.state, hits)
        elif vid == VIEW_INTERNET:
            render_internet(canvas, self.state, hits)
        elif vid == VIEW_MEDIA:
            render_media(canvas, self.state, hits)
        elif vid == VIEW_TAPO:
            with self.state.lock:
                self._plug_targets = self._plug_state()
            render_tapo(canvas, self.state, hits)
        elif vid == VIEW_SPOTIFY:
            render_spotify(canvas, self.state, hits)
        elif vid == VIEW_WASTE:
            render_waste(canvas, self.state, hits)
        elif vid == VIEW_WEATHER:
            render_weather_now(canvas, self.state, hits)
        elif vid == VIEW_HOURLY:
            render_weather_hourly(canvas, self.state, hits)
        elif vid == VIEW_DAILY:
            render_weather_daily(canvas, self.state, hits)
        elif vid == VIEW_AIR:
            render_air_quality(canvas, self.state, hits)
        elif vid == VIEW_RADAR_SK:
            render_radar(canvas, self.state, hits, local=False)
        elif vid == VIEW_RADAR_LOCAL:
            render_radar(canvas, self.state, hits, local=True)
        else:
            render_satellite(canvas, self.state, hits)

        self.hits = hits
        return canvas.convert("RGB")

    def _plug_state(self):
        return tuple((p.ip, p.mac, p.target_on if p.pending_cmd else p.is_on)
                     for p in self.state.tapo.plugs)

    def publish_screen(self, frame, interacted=False):
        """Publish the image and its touch map together, after display.present()."""
        s = self.state
        with s.lock:
            plugs = self._plug_targets if s.view_id == VIEW_TAPO and not s.launcher_open else ()
            controls = (s.view_id, s.launcher_open, s.launcher_page, self.hits, plugs)
            if interacted or controls != self._published_controls:
                s.controls_id += 1
            self._published_controls = controls
            s.screen = frame
            s.screen_id += 1

    def handle_inputs(self, events):
        """Only the display thread may dispatch touches. Physical input takes priority."""
        for event in events:
            self.handle_event(event)
        s = self.state
        with s.lock:
            if s.pending_touch is None:
                return None
            revision, event, done = s.pending_touch
            s.pending_touch = None
            if not done.set_running_or_notify_cancel():
                return None
            changed_plug = (s.view_id == VIEW_TAPO and not s.launcher_open
                            and self._plug_targets != self._plug_state())
            if events or s.pending_app is not None or revision != s.controls_id or changed_plug:
                done.set_result(False)
                return None
            self.handle_event(event)
            return done

    def _step(self, direction):
        if self.state.launcher_open:
            self._execute_action("launcher_page", direction, 0, 0)
        else:
            idx = self.order.index(_menu_view(self.order, self.state.view_id))
            self.switch_to_view(self.order[(idx + direction) % len(self.order)])

    def switch_to_view(self, new_view: int) -> None:
        now = time.monotonic()
        nv = new_view % VIEW_COUNT
        if _menu_view(self.order, nv) not in self.order:
            return
        with self.state.lock:
            self.state.bgg_selected = None
            self.state.market_selected = None
            self.state.camera_fullscreen = False
            self.state.flights.photo_full_key = ""
            self.state.comic_zoom = -1
            self.state.home_priority_index = 0
            self.state.view_id = nv
            self.state.launcher_page = _app_page(self.order,nv)
            self.state.info_card = None
            self.state.detail_request = None
            self.state.media_weekly_qr = False
            self.state.detail_data = None
            if nv == VIEW_FRAME:
                self.state.auto_cycle = False
                self.state.frame.deadline = now + self.state.frame.mode.interval
                self.state.frame.controls_until = 0
            if nv == VIEW_ORBIT:
                self.state.orbit_wake.set()
            self.state.air_history_hours = 0
            self.state.chart_selection.clear()
            self.state.launcher_open = False
            self.state.generation += 1
            if nv == VIEW_CAMERA:
                self.state.cam_wake.set()
            elif nv == VIEW_PRINTER_CAM:
                self.state.printer_cam_wake.set()
            elif nv == VIEW_CALENDAR and self.state.calendar.configured and not self.state.calendar.valid:
                self.state.force_calendar_refresh.set()
            elif nv == VIEW_FLIGHTS:
                if not self.state.flights.valid or (now - self.state.flights.updated_at > 12.0):
                    self.state.force_flight_refresh.set()
            elif nv == VIEW_TAPO and self.state.tapo.auth_ready:
                self.state.force_tapo_refresh.set()
            elif nv == VIEW_SPOTIFY and self.state.spotify.configured:
                self.state.force_spotify_refresh.set()
            elif nv == VIEW_WASTE and not self.state.waste.events:
                self.state.force_waste_refresh.set()

    def _execute_action(self, action: str, payload, tx: int, ty: int) -> bool:
        now = time.monotonic()
        if action == "photo":
            frame=self.state.frame
            if payload=="menu":
                return self._execute_action("launcher",None,tx,ty)
            if payload=="controls":
                frame.controls_until=0 if frame.controls_until else now+5
            else:
                try:
                    if payload=="fit":
                        frame.change("settings",{"fill":not frame.mode.fill})
                    else:
                        frame.change(payload)
                    frame.controls_until=now+5
                except (ValueError,*STORAGE_ERRORS):
                    frame.controls_until=0
            self.state.bump()
            return True
        if action.startswith("comic_"):
            s=self.state
            with s.lock:
                if action=="comic_source":
                    s.comic_source=payload;s.comic_id=None;s.comic_zoom=-1;s.comic_qr=False
                elif action=="comic_select":
                    s.comic_id=payload;s.comic_zoom=-1;s.comic_qr=False
                elif action=="comic_zoom":
                    if payload>=0:
                        entries=s.comics.snapshot()[s.comic_source]["entries"]
                        if entries:s.comic_id=next((x["id"] for x in entries if x["id"]==s.comic_id),entries[0]["id"])
                    s.comic_zoom=payload;s.comic_qr=False
                elif action=="comic_qr":s.comic_qr=not s.comic_qr
                elif action=="comic_refresh":s.comics.refresh_request()
                s.generation+=1;s.auto_cycle=False
            return True
        if action.startswith("lan_"):
            s=self.state
            with s.lock:
                if action=="lan_detail":s.lan_selected=payload
                elif action=="lan_back":s.lan_selected=None
                elif action=="lan_scan":s.lan.request()
                s.generation+=1;s.auto_cycle=False
            return True
        if action=="parking":
            s=self.state
            with s.lock:
                snapshot=s.parking.snapshot()
                kind,value,ident,revision=payload
                if ident==snapshot["id"] and revision==snapshot["revision"]:
                    s.parking.command(kind,value)
                s.generation+=1;s.auto_cycle=False
            return True
        if action=="hashi":
            s=self.state
            with s.lock:
                snapshot=s.hashi.snapshot()
                kind,value,ident,revision=payload
                if ident==snapshot["id"] and revision==snapshot["revision"]:
                    s.hashi.command(kind,value)
                s.generation+=1;s.auto_cycle=False
            return True
        if action=="nonogram":
            s=self.state
            with s.lock:
                snapshot=s.nonogram.snapshot()
                kind,value,ident,revision=payload
                if ident==snapshot["id"] and revision==snapshot["revision"]:
                    s.nonogram.command(kind,value)
                s.generation+=1;s.auto_cycle=False
            return True
        if action=="sokoban":
            s=self.state
            with s.lock:
                snapshot=s.sokoban.snapshot()
                kind,value,ident,revision=payload
                if ident==snapshot["id"] and revision==snapshot["revision"]:
                    s.sokoban.command(kind,value)
                s.generation+=1;s.auto_cycle=False
            return True
        if action=="chess_reset":
            action="chess";payload=("reset",None)
        if action=="chess":
            s=self.state
            with s.lock:
                s.chess.command(*payload);s.generation+=1;s.chess_wake.set();s.auto_cycle=False
            return True
        if action in ("ihrysko_page","ihrysko_open","ihrysko_back","ihrysko_qr"):
            s=self.state
            with s.lock:
                if action=="ihrysko_page":
                    s.ihrysko_page=(s.ihrysko_page+payload)%max(1,(len(s.ihrysko_items)+3)//4)
                    s.ihrysko_selected=None;s.ihrysko_qr=False
                elif action=="ihrysko_open" and payload in {g.id for g in s.ihrysko_items}:
                    s.ihrysko_selected=payload;s.ihrysko_qr=True
                elif action=="ihrysko_back":s.ihrysko_selected=None;s.ihrysko_qr=False
                elif action=="ihrysko_qr":s.ihrysko_selected=None;s.ihrysko_qr=True
                s.generation+=1
            return True
        if action in ("bgg_tab","bgg_page","bgg_open","bgg_back","bgg_detail_page","bgg_qr","bgg_source"):
            s=self.state
            with s.lock:
                if action=="bgg_tab" and payload in (0,1):
                    s.bgg_tab=payload;s.bgg_page=0;s.bgg_selected=None;s.bgg_source_qr=False
                elif action=="bgg_page":
                    pages=max(1,(len(s.bgg_lists[s.bgg_tab])+3)//4)
                    s.bgg_page=(s.bgg_page+payload)%pages;s.bgg_source_qr=False
                elif action=="bgg_open" and request_bgg(s,payload):
                    s.bgg_selected=payload;s.bgg_detail_page=0;s.bgg_source_qr=False
                elif action=="bgg_back":
                    s.bgg_selected=None;s.bgg_source_qr=False
                elif action=="bgg_source":
                    s.bgg_selected=None;s.bgg_source_qr=not s.bgg_source_qr
                elif action=="bgg_detail_page":
                    s.bgg_detail_page+=payload or 1
                elif action=="bgg_qr":
                    s.bgg_detail_page=payload
                s.generation+=1
            return True
        if action == "priority_next":
            self.state.home_priority_index += 1
            self.state.bump()
            return True
        if action == "camera_fullscreen":
            self.state.camera_fullscreen = not self.state.camera_fullscreen
            self.state.bump()
            return True
        if action == "prev":
            self._step(-1)
            return True
        if action == "next":
            self._step(1)
            return True
        if action == "launcher":
            with self.state.lock:
                self.state.launcher_open = True
                self.state.generation += 1
            return True
        if action == "close_launcher":
            with self.state.lock:
                self.state.launcher_open = False
                self.state.generation += 1
            if self.state.view_id == VIEW_CAMERA:
                self.state.cam_wake.set()
            elif self.state.view_id == VIEW_PRINTER_CAM:
                self.state.printer_cam_wake.set()
            elif self.state.view_id == VIEW_ORBIT:
                self.state.orbit_wake.set()
            return True
        if action == "home_tonight":
            self.state.tonight_tab = payload
            self.state.tonight_page = 0
            self.switch_to_view(VIEW_TONIGHT)
            return True
        if action == "goto":
            if self.state.launcher_open:
                self.state.auto_cycle = False
            if payload == VIEW_TRAFFIC:
                s = self.state
                s.traffic_page = 0
                s.traffic_tab = 1
            self.switch_to_view(int(payload))
            return True
        if action.startswith("goto_"):
            self.switch_to_view(int(action.split("_", 1)[1]))
            return True
        if action == "toggle_dim":
            with self.state.lock:
                enabled = not self.cfg.auto_night_dim
                try:
                    if self.config_path is not None:
                        merge(self.config_path, {"display.auto_night_dim": enabled})
                except (OSError, ValueError, TypeError, AttributeError):
                    self.dim_save_error_until = now + 3
                else:
                    self.cfg.auto_night_dim = enabled
                    self.dim_save_error_until = 0.0
                self.state.generation += 1
            return True
        if action == "toggle_auto":
            with self.state.lock:
                self.state.auto_cycle = not self.state.auto_cycle
                self.state.auto_cycle_next = now + float(self.cfg.auto_cycle_sec)
                self.state.auto_pause_until = 0.0
                self.state.generation += 1
            return True
        if action == "chart_row":
            key, fraction = payload
            with self.state.lock:
                self.state.chart_selection[key] = max(0.0, min(1.0, fraction))
                self.state.generation += 1
            return True
        if action == "chart_select":
            key, left, right = payload
            if right > left:
                with self.state.lock:
                    self.state.chart_selection[key] = max(0.0, min(1.0, (tx-left)/(right-left)))
                    self.state.generation += 1
            return True
        if action in ("market_open","market_back","market_range"):
            with self.state.lock:
                s=self.state
                if s.view_id!=VIEW_FUEL:return True
                if action=="market_open" and payload in ("brent","gold","petrol","diesel"):
                    s.market_selected=payload
                    s.chart_selection.pop("market-"+payload,None)
                elif action=="market_back":
                    s.market_selected=None
                elif action=="market_range" and s.market_selected:
                    s.market_days={30:90,90:365,365:30}[s.market_days]
                    s.chart_selection.pop("market-"+s.market_selected,None)
                s.generation+=1
            return True
        if action == "radar_product":
            with self.state.lock:
                self.state.radar_product = "cmax" if self.state.radar_product == "precip" else "precip"
                self.state.radar_frame_idx = 0
                self.state.radar_selected_stamp = None
                self.state.radar_play = False
                self.state.generation += 1
            return True
        if action == "radar_frame":
            with self.state.lock:
                frames = self.state.radar.precip_frames if self.state.radar_product == "precip" else self.state.radar.frames
                if frames:
                    self.state.radar_frame_idx = min(range(len(frames)), key=lambda i: abs(frames[i].stamp-payload))
                    self.state.radar_selected_stamp = frames[self.state.radar_frame_idx].stamp
                    self.state.radar_play = False
                    self.state.generation += 1
            return True
        if action == "air_history":
            with self.state.lock:
                self.state.air_history_hours = 24
                self.state.chart_selection.pop("air", None)
                self.state.generation += 1
            return True
        if action == "air_current":
            with self.state.lock:
                self.state.air_history_hours = 0
                self.state.chart_selection.pop("air", None)
                self.state.generation += 1
            return True
        if action == "air_period":
            if payload in (24, 168):
                with self.state.lock:
                    self.state.air_history_hours = int(payload)
                    self.state.chart_selection.pop("air", None)
                    self.state.generation += 1
            return True
        if action == "refresh":
            with self.state.lock:
                self.state.launcher_open = False
                self.state.status_msg = "Obnovujem..."
                self.state.generation += 1
            self.state.force_refresh.set()
            self.state.force_calendar_refresh.set()
            self.state.force_flight_refresh.set()
            self.state.force_tapo_refresh.set()
            self.state.force_spotify_refresh.set()
            self.state.force_media.set()
            self.state.force_fuel.set()
            self.state.traffic_wake.set()
            self.state.releases_wake.set()
            self.state.orbit_wake.set()
            return True
        if action in ("tv_group","tv_page","tv_select"):
            from ..services.tvguide import GROUPS, CHANNELS
            with self.state.lock:
                s=self.state
                if action=="tv_group" and type(payload) is int and 0<=payload<len(GROUPS):
                    s.tv_group=payload;s.tv_page=0;s.tv_selected=None
                elif action=="tv_page" and type(payload) is int:
                    s.tv_page=max(0,min(s.tv_page+payload,(len(GROUPS[s.tv_group][1])-1)//8));s.tv_selected=None
                elif action=="tv_select" and (payload is None or payload in CHANNELS):
                    s.tv_selected=payload
                s.generation+=1
            return True
        if action in (
            "lightning",
            "notice",
            "read_all",
            "info_card",
            "road_tab",
            "tonight_tab",
            "release_tab",
            "page",
            "update_list",
        ):
            s = self.state
            with s.lock:
                if action == "lightning":
                    s.show_lightning = not s.show_lightning
                elif action == "notice":
                    payload.unread = False
                    if payload.target == VIEW_RADAR_LOCAL:
                        s.show_lightning = True
                        s.radar_frame_idx = 0
                        s.radar_selected_stamp = None
                    if payload.target == VIEW_INTERNET:
                        s.net_page = 2
                    self.switch_to_view(payload.target)
                    if payload.target == VIEW_COMICS and payload.comic_source is not None:
                        s.comic_source = payload.comic_source
                        s.comic_id = payload.comic_id
                        s.comic_qr = False
                elif action == "read_all":
                    for notice in s.notices:
                        notice.unread = False
                elif action == "info_card":
                    s.info_card = payload
                elif action == "road_tab":
                    s.traffic_tab = payload
                    s.traffic_page = 0
                elif action == "tonight_tab":
                    s.tonight_tab = payload
                    s.tonight_page = 0
                elif action == "release_tab":
                    s.release_tab = payload
                    s.release_page = 0
                elif action == "page":
                    attr = {
                        VIEW_INBOX: "inbox_page",
                        VIEW_TRAFFIC: "traffic_page",
                        VIEW_RELEASES: "release_page",
                        VIEW_TONIGHT: "tonight_page",
                    }.get(s.view_id)
                    if attr:
                        setattr(s, attr, payload)
                elif action == "update_list":
                    {VIEW_TRAFFIC:s.traffic_wake,VIEW_TONIGHT:s.tonight_wake,VIEW_RELEASES:s.releases_wake}[s.view_id].set()
                s.generation += 1
            return True
        if action in ("launcher_page", "launcher_tab"):
            page = payload if action == "launcher_tab" else self.state.launcher_page + payload
            self.state.launcher_page = page % len(app_pages(self.order))
            self.state.bump()
            return True
        if action in ("detail","detail_back","trailer","imdb_detail","release_meta","net_tab","fuel_range","next_sat","orbit_refresh"):
            with self.state.lock:
                if action == "net_tab":
                    self.state.net_page = payload
                    self.state.chart_selection.pop("net", None)
                elif action == "fuel_range":
                    self.state.fuel_weeks = 52 if self.state.fuel_weeks == 12 else 12
                    self.state.chart_selection.pop("fuel", None)
                elif action in ("next_sat","orbit_refresh"):
                    if action == "next_sat":
                        self.state.orbit_index = (self.state.orbit_index+1) % len(self.state.orbit_names)
                        self.state.orbit_data = None
                    self.state.orbit_wake.set()
                elif action == "trailer":
                    self.state.detail_page = 0 if self.state.detail_page==1 else 1
                elif action == "imdb_detail":
                    self.state.detail_page = 0 if self.state.detail_page==2 else 2
                elif action == "release_meta":
                    self.state.detail_page = 0 if self.state.detail_page==3 else 3
                else:
                    self.state.detail_request = payload if action == "detail" else None
                    self.state.detail_data = None
                    self.state.detail_page = 0
                    self.state.detail_wake.set()
                self.state.generation += 1
            return True
        if action == "internet_test":
            with self.state.lock:
                if not self.state.measuring:
                    self.state.measure_now.set()
            return True
        if action == "internet_range":
            with self.state.lock:
                self.state.chart_selection.pop("net", None)
                self.state.internet_hours = {24: 168, 168: 720, 720: 1, 1: 6, 6: 24}[self.state.internet_hours]
                self.state.generation += 1
            return True
        if action == "media_refresh":
            if self.state.media_weekly:
                from ..services.weekly import request
                request(self.state)
            else:self.state.force_media.set()
            return True
        if action in ("media_tab", "media_page","media_period","weekly_chart_qr"):
            with self.state.lock:
                if action == "media_tab":
                    self.state.media_tab = payload
                    self.state.media_page = 0
                elif action=="media_period":
                    self.state.media_weekly=bool(payload);self.state.media_page=0;self.state.media_weekly_qr=False
                elif action=="weekly_chart_qr":
                    self.state.media_weekly_qr=not self.state.media_weekly_qr
                else:
                    self.state.media_page = 1 - self.state.media_page
                self.state.generation += 1
            return True
        if action == "cal_refresh":
            with self.state.lock:
                self.state.calendar.error = ""
                self.state.generation += 1
            self.state.force_calendar_refresh.set()
            return True
        if action == "cam_rescan":
            with self.state.lock:
                self.state.camera.status = "Hľadám kameru znova..."
                self.state.generation += 1
            self.state.force_cam_rescan.set()
            self.state.cam_wake.set()
            return True
        if action == "printer_cam_reconnect":
            with self.state.lock:
                self.state.printer_camera.status = "Pripájam Xiaomi C100..."
                self.state.printer_camera.frame_img = None
                self.state.generation += 1
            self.state.force_printer_cam_reconnect.set()
            self.state.printer_cam_wake.set()
            return True
        if action == "flight_range":
            with self.state.lock:
                self.state.flights.range_idx = (self.state.flights.range_idx + 1) % 3
                self.state.generation += 1
            self.state.force_flight_refresh.set()
            return True
        if action in ("flight_photo_full","flight_photo_close"):
            with self.state.lock:
                key=str(payload or "")
                image=self.state.flights.photos.get(key)
                self.state.flights.photo_full_key=key if action=="flight_photo_full" and image and image.status=="ok" else ""
                self.state.generation+=1
            return True
        if action == "flight_next":
            with self.state.lock:
                ac = self.state.flights.aircraft
                if ac:
                    cur = self.state.flights.focus_idx
                    nxt = (cur + 1) % len(ac)
                    self.state.flights.focus_idx = nxt
                    self.state.flights.locked_call = ac[nxt].call
                    self.state.flights.photo_full_key = ""
                    request_flight_photo(self.state,ac[nxt])
                    if not ac[nxt].on_ground and get_cached_route(self.state, ac[nxt].call) is None:
                        self.state.flights.route_req_call = ac[nxt].call
                    self.state.generation += 1
            self.state.force_flight_refresh.set()
            return True
        if action == "tapo_toggle":
            idx = int(payload)
            with self.state.lock:
                if 0 <= idx < len(self.state.tapo.plugs):
                    p = self.state.tapo.plugs[idx]
                    cur_on = p.target_on if p.pending_cmd else p.is_on
                    p.target_on = not cur_on
                    p.pending_cmd = True
                    self.state.generation += 1
            self.state.tapo_cmd_event.set()
            return True
        if action == "tapo_all_off":
            with self.state.lock:
                for p in self.state.tapo.plugs:
                    if p.is_on or (p.pending_cmd and p.target_on):
                        p.target_on = False
                        p.pending_cmd = True
                self.state.generation += 1
            self.state.tapo_cmd_event.set()
            return True
        if action == "tapo_refresh":
            self.state.force_tapo_refresh.set()
            self.state.tapo_cmd_event.set()
            return True
        if action == "tapo_rescan":
            with self.state.lock:
                self.state.tapo.status = "Skenujem znova..."
                self.state.generation += 1
            self.state.force_tapo_rescan.set()
            self.state.tapo_cmd_event.set()
            return True
        if action == "spotify_prev":
            with self.state.lock:
                self.state.spotify.pending_cmd = "prev"
                self.state.spotify.status = "Predošlá..."
                self.state.generation += 1
            self.state.spotify_cmd_event.set()
            return True
        if action == "spotify_next":
            with self.state.lock:
                self.state.spotify.pending_cmd = "next"
                self.state.spotify.status = "Ďalšia..."
                self.state.generation += 1
            self.state.spotify_cmd_event.set()
            return True
        if action == "spotify_toggle":
            with self.state.lock:
                sp = self.state.spotify
                cur = True if sp.pending_cmd == "play" else (False if sp.pending_cmd == "pause" else sp.playing)
                sp.pending_cmd = "pause" if cur else "play"
                sp.status = "Pauzujem..." if cur else "Spúšťam..."
                self.state.generation += 1
            self.state.spotify_cmd_event.set()
            return True
        if action == "spotify_shuffle":
            with self.state.lock:
                sp = self.state.spotify
                cur = sp.target_shuffle if sp.pending_cmd == "shuffle" else sp.shuffle
                sp.target_shuffle = not cur
                sp.pending_cmd = "shuffle"
                sp.status = "Shuffle ZAP..." if sp.target_shuffle else "Shuffle VYP..."
                self.state.generation += 1
            self.state.spotify_cmd_event.set()
            return True
        if action == "spotify_vol_delta":
            delta = int(payload)
            with self.state.lock:
                sp = self.state.spotify
                base = sp.target_vol if sp.pending_cmd == "volume" else (sp.volume if sp.volume >= 0 else 50)
                sp.target_vol = max(0, min(100, base + delta))
                sp.pending_cmd = "volume"
                sp.status = f"Hlasitosť {sp.target_vol}%"
                self.state.generation += 1
            self.state.spotify_cmd_event.set()
            return True
        if action == "spotify_vol_slider":
            sx0, sx1 = payload
            pct = int(round((tx - sx0) * 100.0 / max(1, sx1 - sx0)))
            pct = max(0, min(100, ((pct + 2) // 5) * 5))
            with self.state.lock:
                self.state.spotify.target_vol = pct
                self.state.spotify.pending_cmd = "volume"
                self.state.spotify.status = f"Hlasitosť {pct}%"
                self.state.generation += 1
            self.state.spotify_cmd_event.set()
            return True
        if action == "waste_toggle_zko":
            with self.state.lock:
                self.state.waste.zko_28d = not self.state.waste.zko_28d
            rebuild_waste_offline(self.state)
            self.state.force_waste_refresh.set()
            return True
        if action == "radar_toggle_play":
            with self.state.lock:
                self.state.radar_play = not self.state.radar_play
                frames = self.state.radar.precip_frames if self.state.radar_product == "precip" else self.state.radar.frames
                if self.state.radar_play:
                    if frames and self.state.radar_selected_stamp is not None:
                        stamp = self.state.radar_selected_stamp
                        self.state.radar_frame_idx = min(range(len(frames)), key=lambda i: abs(frames[i].stamp-stamp))
                    self.state.radar_selected_stamp = None
                elif frames:
                    self.state.radar_selected_stamp = frames[min(self.state.radar_frame_idx, len(frames)-1)].stamp
                self.state.generation += 1
            return True
        return False

    def _try_flight_scope_pick(self, tx: int, ty: int) -> bool:
        with self.state.lock:
            pts = list(self.state.flight_screen_pts)
            ac = self.state.flights.aircraft
            best_idx = -1
            best_d2 = 26 * 26
            for idx, sx, sy in pts:
                d2 = (tx - sx) ** 2 + (ty - sy) ** 2
                if d2 <= best_d2:
                    best_d2 = d2
                    best_idx = idx
            if 0 <= best_idx < len(ac):
                call = ac[best_idx].call
                self.state.flights.focus_idx = best_idx
                self.state.flights.locked_call = call
                self.state.flights.photo_full_key = ""
                request_flight_photo(self.state,ac[best_idx])
                if not ac[best_idx].on_ground and get_cached_route(self.state, call) is None:
                    self.state.flights.route_req_call = call
                self.state.generation += 1
                self.state.force_flight_refresh.set()
                return True
        return False

    def handle_event(self, ev: TouchEvent) -> None:
        now = time.monotonic()
        with self.state.lock:
            self.state.wake_until = now + 15.0
            if ev.kind != "down":
                self.state.auto_pause_until = now + 60.0

        if ev.kind == "down":
            return

        # Fullscreen has no visible controls. Tap returns to the reader,
        # vertical swipes read a tall strip, horizontal swipes change issue.
        s=self.state
        if s.view_id==VIEW_COMICS and not s.launcher_open and s.comic_zoom>=0:
            with s.lock:
                entries=s.comics.snapshot()[s.comic_source]["entries"]
                index=next((i for i,x in enumerate(entries) if x["id"]==s.comic_id),0)
                if ev.kind in ("swipe_left","swipe_right"):
                    target=index+(1 if ev.kind=="swipe_left" else -1)
                    if 0<=target<len(entries):s.comic_id=entries[target]["id"]
                    s.comic_zoom=-1
                elif ev.kind in ("swipe_up","swipe_down"):
                    pic=s.comics.get(entries[index]["id"]) if entries else None
                    if pic:
                        # Compute page count without changing source or leaving screen.
                        import math
                        span=max(0,round(pic[2].height*SCREEN_W/pic[2].width)-SCREEN_H)
                        count=math.ceil(span/(SCREEN_H-48))+1
                        s.comic_zoom=max(0,min(count-1,s.comic_zoom+(1 if ev.kind=="swipe_up" else -1)))
                    else:s.comic_zoom=-1
                elif ev.kind in ("tap","double_tap","long_press","key"):
                    s.comic_zoom=-1
                else:return
                s.generation+=1
                return

        if ev.kind == "key":
            k = ev.key
            if k == "next":
                self._step(1)
            elif k == "prev":
                self._step(-1)
            elif k == "menu":
                with self.state.lock:
                    self.state.launcher_open = not self.state.launcher_open
                    self.state.generation += 1
            elif k == "refresh":
                self._execute_action("refresh", None, 0, 0)
            elif k == "autocycle":
                self._execute_action("toggle_auto", None, 0, 0)
            elif k == "long":
                self._handle_long_press()
            return

        if ev.kind == "swipe_down":
            with self.state.lock:
                self.state.launcher_open = True
                self.state.generation += 1
            return

        if ev.kind == "swipe_up":
            if self.state.launcher_open:
                self._execute_action("close_launcher", None, 0, 0)
            elif VIEW_HOME in self.order:
                self.switch_to_view(VIEW_HOME)
            return

        if ev.kind in ("swipe_left", "swipe_right"):
            if self.state.view_id==VIEW_BGG and not self.state.launcher_open:
                self._execute_action("ihrysko_page",
                                     1 if ev.kind=="swipe_left" else -1,ev.x,ev.y)
                return
            if (self.state.view_id==VIEW_FRAME and not self.state.launcher_open
                and len(self.state.frame.mode.playlist)>1):
                self._execute_action("photo","next" if ev.kind=="swipe_left" else "prev",ev.x,ev.y)
                return
            self._step(1 if ev.kind == "swipe_left" else -1)
            return

        if ev.kind == "long_press":
            if self.state.launcher_open:
                self._execute_action("close_launcher", None, 0, 0)
            else:
                self._handle_long_press()
            return

        if ev.kind in ("tap", "double_tap"):
            for hz in reversed(self.hits):
                if hz.contains(ev.x, ev.y):
                    if self._execute_action(hz.action, hz.payload, ev.x, ev.y):
                        return

            if not self.state.launcher_open and self.state.view_id == VIEW_FLIGHTS:
                if self._try_flight_scope_pick(ev.x, ev.y):
                    return

            if ev.kind == "double_tap" and not self.state.launcher_open:
                with self.state.lock:
                    self.state.launcher_open = True
                    self.state.generation += 1
                return

    def _handle_long_press(self) -> None:
        vid = self.state.view_id
        if vid == VIEW_CAMERA:
            self._execute_action("cam_rescan", None, 0, 0)
        elif vid == VIEW_PRINTER_CAM:
            self._execute_action("printer_cam_reconnect", None, 0, 0)
        elif vid == VIEW_FLIGHTS:
            self._execute_action("flight_range", None, 0, 0)
        elif vid == VIEW_FUEL:
            self.state.force_fuel.set()
        elif vid == VIEW_ORBIT:
            self.state.orbit_wake.set()
        elif vid == VIEW_INTERNET:
            self._execute_action("internet_range", None, 0, 0)
        elif vid == VIEW_MEDIA:
            self._execute_action("media_refresh", None, 0, 0)
        elif vid == VIEW_TAPO:
            self._execute_action("tapo_rescan", None, 0, 0)
        elif vid == VIEW_SPOTIFY:
            self._execute_action("spotify_shuffle", None, 0, 0)
        elif vid == VIEW_WASTE:
            self._execute_action("waste_toggle_zko", None, 0, 0)
        elif vid in (VIEW_RADAR_SK, VIEW_RADAR_LOCAL):
            self._execute_action("radar_toggle_play", None, 0, 0)
        else:
            self._execute_action("refresh", None, 0, 0)

    def tick(self) -> tuple[bool, int]:
        now = time.monotonic()
        dirty = False

        with self.state.lock:
            if self.state.pending_app is not None:
                target = self.state.pending_app
                self.state.pending_app = None
                if target in self.order:
                    self.state.auto_cycle = False
                    self.state.wake_until = now + 15
                    self._execute_action("goto", target, 0, 0)
                    dirty = True
            if not self.state.launcher_open and self.state.frame.tick(
                now,self.state.view_id==VIEW_FRAME,self.state.view_id==VIEW_HOME and VIEW_FRAME in self.order
            ):
                dirty=True
            if self.dim_save_error_until and now >= self.dim_save_error_until:
                self.dim_save_error_until = 0.0
                dirty = True
            if self.cfg.auto_night_dim:
                loc = datetime.datetime.now()
                cur_m = loc.hour * 60 + loc.minute
                fc = self.state.forecast
                if fc.valid and fc.sunrise_min > 0 and fc.sunset_min > fc.sunrise_min:
                    is_night = (cur_m < fc.sunrise_min) or (cur_m >= fc.sunset_min)
                else:
                    is_night = (cur_m < 390) or (cur_m >= 1260)
                awake = now < self.state.wake_until
                new_dim = is_night and not awake
                if new_dim != self.state.night_dimmed:
                    self.state.night_dimmed = new_dim
                    dirty = True
                target_br = self.cfg.night_brightness if new_dim else self.cfg.day_brightness
            else:
                self.state.night_dimmed = False
                target_br = self.cfg.day_brightness

            if self.state.brightness_pct != target_br:
                diff = target_br - self.state.brightness_pct
                step = diff if abs(diff) <= 6 else (6 if diff > 0 else -6)
                self.state.brightness_pct += step
                dirty = True

            if (
                self.state.auto_cycle
                and not self.state.launcher_open
                and self.state.view_id not in (VIEW_CAMERA, VIEW_PRINTER_CAM, VIEW_FRAME)
                and now >= self.state.auto_pause_until
                and now >= self.state.auto_cycle_next
            ):
                cur_v = _menu_view(self.order, self.state.view_id)
                idx = self.cycle.index(cur_v) if cur_v in self.cycle else -1
                nxt_v = self.cycle[(idx + 1) % len(self.cycle)]
                self.state.auto_cycle_next = now + float(self.cfg.auto_cycle_sec)
                self.switch_to_view(nxt_v)
                dirty = True

            br = self.state.brightness_pct
        return dirty, br
