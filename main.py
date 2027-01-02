#!/usr/bin/env python3
"""Meteo SK 8.0 for Raspberry Pi 3B + 3.5" 480x320 XPT2046 Touch Display."""

from __future__ import annotations

import argparse
import datetime
import os
import signal
import sys
import time
from pathlib import Path

from meteo_sk.config import LocalCache, load_config
from meteo_sk.constants import (
    VIEW_CALENDAR,
    VIEW_CAMERA,
    VIEW_CLOCK,
    VIEW_COUNT,
    VIEW_FLIGHTS,
    VIEW_INTERNET,
    VIEW_ORBIT, VIEW_NAMES, VIEW_HOME, VIEW_TRAFFIC, VIEW_TONIGHT, VIEW_RELEASES,
    VIEW_PRINTER_CAM,
    VIEW_RADAR_LOCAL,
    VIEW_RADAR_SK,
    VIEW_SPOTIFY,
    VIEW_AIR,
    VIEW_WEATHER,
)
from meteo_sk.hardware.display import PygameDisplay, create_display
from meteo_sk.hardware.touch import TouchManager
from meteo_sk.services.scheduler import ServiceScheduler
from meteo_sk.state import AppState
from meteo_sk.ui.renderer import UIController


def _populate_demo_state(state: AppState) -> None:
    """Populate realistic Slovak demo data for --render-demo offline preview."""
    from PIL import Image, ImageDraw
    from meteo_sk.services.waste import rebuild_waste_offline
    from meteo_sk.state import AirData, AirHour, AlertData, DaySlot, Flight, ForecastData, HourSlot, RadarFrame, RouteInfo, TapoPlug

    now = time.time()
    state.located = True
    state.home_lat, state.home_lon = 48.0439, 17.2533
    state.place_name = "Hamuliakovo"
    state.district_name = "Senec"
    state.status_msg = "OK"
    from meteo_sk.services.chess_puzzle import puzzle
    state.chess.load(puzzle({"puzzle":{"id":"DEMO","rating":900,"solution":["d8h4"],
        "themes":["mateIn1"],"fen":"rnbqkbnr/pppp1ppp/8/4p3/6P1/5P2/PPPPP2P/RNBQKBNR b KQkq g3 0 2","lastMove":"g2g4"}},now))
    # Synthetic BGG UI fixture; never shipped as a live ranking.
    from meteo_sk.services.boardgames import Game
    samples = [
        (900000001,"Mists of the Harbor",2026,8.4,3.2,"1–4","70–100 min",12,"Investigate a fog-shrouded port, gather clues and collaborate before the tide rises."),
        (900000002,"Forest of Lanterns",2026,7.9,2.1,"2–5","35–50 min",10,"Build pathways through a luminous woodland and collect lanterns for the winter festival."),
        (900000003,"The Brass Observatory",2025,8.1,3.8,"1–4","90–120 min",14,"Build a network of observatories and decode the messages hidden in the night sky."),
        (900000004,"Midnight Express",2026,7.6,1.9,"2–6","25–40 min",8,"Bluff and deduce as a mysterious passenger boards the last train."),
        (900000005,"Citadel of Glass",2025,7.8,2.7,"2–4","60 min",10,"Construct a city from transparent tiles while competing for scarce materials."),
        (900000006,"Ember & Tide",2026,8.0,2.4,"1–5","45–90 min",10,"Cooperate to restore an island through shifting seasons."),
    ]
    state.bgg_lists=[[r[0] for r in samples],[samples[i][0] for i in (1,3,4,0,5,2)]]
    state.bgg_at=state.bgg_imported_at=now
    state.bgg_configured=True
    state.bgg_status="OK"
    for idx,(ident,title,year,rating,weight,players,duration,age,desc) in enumerate(samples):
        state.bgg_games[ident]=Game(ident,title,year,rating=rating,weight=weight,players=players,duration=duration,age=age,
            description=desc,categories=("Adventure","Strategy"),mechanisms=("Hand Management","Set Collection"),detailed=True)
        im=Image.new("RGB",(112,142),[(25,70,91),(22,83,56),(92,62,33),(62,36,82),(36,59,92),(96,44,33)][idx])
        p=ImageDraw.Draw(im);p.rounded_rectangle((7,7,105,135),radius=6,outline=(240,210,153),width=2)
        p.ellipse((25,32,87,94),outline=(220,214,178),width=3)
        p.polygon([(56,25),(80,90),(32,90)],outline=(240,210,153),width=3)
        p.text((56,118),"DEMO",fill="white",anchor="mm")
        state.bgg_covers[ident]=im


    state.forecast = ForecastData(
        valid=True,
        updated_at=now,
        temp=16.4,
        feels_like=15.8,
        humidity=62,
        wind_kmh=14.2,
        wind_deg=315,
        pressure=1019,
        pressure_trend=1,
        pressure_delta=1.4,
        rain_mm=0.0,
        wmo=2,
        is_day=True,
        sunrise="06:42",
        sunset="19:14",
        sunrise_min=6 * 60 + 42,
        sunset_min=19 * 60 + 14,
        hours=[
            HourSlot((10 + i) % 24, 14.0 + 4.0 * (1 - abs(i - 5) / 5.0), [10, 15, 25, 45, 70, 55, 30, 15, 10, 5, 5, 10][i], 0.0, [1, 2, 2, 3, 61, 80, 2, 1, 0, 0, 0, 1][i])
            for i in range(12)
        ],
        days=[
            DaySlot(0, "2026-12-29", 9.0, 18.0, 35, 2),
            DaySlot(1, "2026-12-30", 11.0, 20.0, 15, 1),
            DaySlot(2, "2026-12-31", 8.0, 15.0, 75, 61),
            DaySlot(3, "2027-01-01", 6.0, 13.0, 40, 80),
            DaySlot(4, "2027-01-02", 7.0, 17.0, 10, 0),
        ],
    )
    state.air = AirData(valid=True, updated_at=now, aqi=24, pm25=7.4, pm10=14.2, uv=4.3, o3=62.0, no2=11.0, pollen_max=28, pollen_kind=2)
    # Synthetic example only; runtime history comes from Open-Meteo.
    end = int(now // 3600) * 3600
    state.air.history_end = end
    state.air.history = [
        AirHour(end - (168 - i) * 3600, 20 + (i % 23) * 2.1,
                5 + (i % 17) * 1.4, 8 + (i % 29) * 1.7)
        for i in range(169)
    ]
    state.alert = AlertData(valid=True, level=1, event="Silný vietor", until="do 18:00", updated_at=now)
    rebuild_waste_offline(state)

    state.flights.valid = True
    state.flights.updated_at = time.monotonic()
    state.flights.range_idx = 1
    state.flights.total_seen = 6
    state.flights.aircraft = [
        Flight("RYR4821", "B738", 48.16, 17.19, 3450, 512, 295, 7.2, 14.2, 1000, False, False),
        Flight("AUA803", "A320", 48.09, 16.82, 7820, 748, 112, -4.5, 31.5, 2214, False, False),
        Flight("WZZ291", "A21N", 47.92, 17.56, 10950, 842, 48, 0.0, 26.8, 3412, False, False),
        Flight("OMA143", "B789", 48.32, 17.64, 11580, 895, 305, 0.2, 41.2, 5122, False, False),
    ]
    # Synthetic route solely for visual demo; actual live route is looked up.
    state.flights.route_cache["RYR4821"] = RouteInfo("RYR4821", "BTS", "BUD", "Ryanair", True,
                                                     time.monotonic(), (48.1702, 17.2127), (47.4369, 19.2556))
    state.flights.route_cache["AUA803"] = RouteInfo("AUA803", "VIE", "BTS", "Austrian", True,
                                                   time.monotonic(), (48.1103, 16.5697), (48.1702, 17.2127))

    state.tapo.auth_ready = True
    state.tapo.scanned = True
    state.tapo.status = "Pripravené"
    state.tapo.plugs = [
        TapoPlug("192.168.0.141", "Obývačka lampa", "P110", "", True, True, True, True, 42000, 380),
        TapoPlug("192.168.0.142", "Akvárium", "P110", "", True, True, True, True, 118000, 1420),
        TapoPlug("192.168.0.143", "Terasa svetlo", "P100", "", True, False, False, True, 0, 0),
        TapoPlug("192.168.0.144", "Kávovar", "P115", "", True, False, True, True, 0, 210),
    ]

    state.spotify.configured = True
    state.spotify.active = True
    state.spotify.playing = True
    state.spotify.shuffle = True
    state.spotify.volume = 65
    state.spotify.progress_ms = 112000
    state.spotify.duration_ms = 228000
    state.spotify.sync_ts = time.monotonic()
    state.spotify.track = "Blinding Lights"
    state.spotify.artist = "The Weeknd"
    state.spotify.device = "Obývačka Repro"
    state.spotify.status = "OK"
    cov = Image.new("RGB", (148, 148), (18, 22, 44))
    cd = ImageDraw.Draw(cov)
    cd.ellipse((24, 24, 124, 124), fill=(220, 48, 92), outline=(255, 200, 70), width=4)
    cd.ellipse((58, 58, 90, 90), fill=(18, 22, 44))
    state.spotify.cover_img = cov

    # Synthetic radar echo blob over western Slovakia for visual check
    raw_rad = Image.new("RGBA", (800, 550), (0, 0, 0, 0))
    rd = ImageDraw.Draw(raw_rad)
    rd.ellipse((240, 250, 410, 360), fill=(0, 214, 244, 210))
    rd.ellipse((275, 275, 365, 335), fill=(104, 252, 52, 225))
    rd.ellipse((300, 290, 340, 320), fill=(255, 220, 0, 235))
    state.radar.frames = [RadarFrame(stamp=now - i * 300, raw_png=raw_rad) for i in range(6)]
    state.radar.rain_near = True
    from meteo_sk.services.local_info import Card
    from meteo_sk.services.commute import Trip, ROUTES
    from meteo_sk.services.notifications import Monitor, Notice

    state.demo = True
    for i, frame in enumerate(state.radar.frames):
        frame.strikes = [(17.42 + i * 0.04, 48.13), (17.65 + i * 0.04, 48.19), (17.68, 48.03), (17.97, 48.04)]
    state.traffic_tab = 1
    state.has_routing = True
    for i, route in enumerate(ROUTES):
        state.routes[route] = Trip([32, 27, 22, 10][i], [7, 15, 1, 1][i], route.metres/1000, now)
    state.tonight = [[Card(title,info,score+" / 10") for title,info,score in (
        ("Duna", "Sci-fi  •  Max", "7,8"), ("Môj sused Totoro", "Animovaný  •  Netflix", "8,0"),
        ("Grandhotel Budapešť", "Komédia  •  Disney+", "8,1"), ("Interstellar", "Sci-fi  •  Max", "8,5"))], []]
    state.tonight_notes = ["", "Vyber seriály v mobile v časti Večer"]
    state.road_reports = [Card("I/63 • Rovinka", "Suchá vozovka", "Vozovka")]
    state.roads_at = now
    state.release_times = [now, now]
    state.releases = [
        [
            Card(
                name,
                (("x-bionic · Tuli" if i%2 else "Aupark")+"  •  "+kind) if tab else kind,
                (datetime.date.today() + datetime.timedelta(days=2 + i)).isoformat() if not tab else "",
                ("https://www.tulicinema.com/" if i%2 else "https://www.cinemacity.sk/cinemas/aupark/1010") if tab else "https://www.cine-max.sk/filmy/",
            )
            for i, (name, kind) in enumerate(
                [
                    ("Zimné ráno", "Dráma  •  104 min"),
                    ("Na konci ulice", "Komédia  •  96 min"),
                    ("Modré hlbiny", "Dokument  •  85 min"),
                    ("Posledný vlak", "Triler  •  108 min"),
                ]
            )
        ]
        for tab in range(2)
    ]
    state.notices = [
        Notice(now - 300, "Internet je späť", "Kontrola spojenia prešla", VIEW_INTERNET, False),
        Notice(now - 480, "Výpadok internetu", "Internet nedostupný", VIEW_INTERNET, False),
    ]
    Monitor().update(state, now)

    # Sample live IP camera scene to demonstrate the fullscreen translucent HUD
    cam_bg = Image.new("RGB", (480, 320), (34, 46, 62))
    cd2 = ImageDraw.Draw(cam_bg)
    for y in range(180):
        c = (24 + y // 4, 44 + y // 3, 74 + y // 3)
        cd2.line((0, y, 480, y), fill=c)
    cd2.rectangle((0, 180, 480, 320), fill=(46, 56, 48))
    cd2.polygon([(0, 185), (160, 145), (340, 165), (480, 138), (480, 190), (0, 190)], fill=(38, 52, 46))
    cd2.polygon([(140, 320), (215, 195), (275, 195), (360, 320)], fill=(68, 72, 78))
    cd2.rectangle((56, 118, 170, 215), fill=(76, 84, 96), outline=(110, 120, 134), width=2)
    cd2.polygon([(48, 120), (113, 82), (178, 120)], fill=(94, 52, 44))
    cd2.rectangle((84, 144, 118, 174), fill=(224, 196, 124))
    cd2.rectangle((128, 144, 152, 174), fill=(224, 196, 124))
    state.camera.found = True
    state.camera.is_mjpeg = True
    state.camera.fps = 12.0
    state.camera.status = "LIVE"
    state.camera.frame_img = cam_bg

    # Sample EUMETSAT satellite cloud preview
    sat = Image.new("RGB", (480, 284), (16, 36, 62))
    sd = ImageDraw.Draw(sat)
    for cx, cy, rx, ry, col in (
        (110, 90, 95, 48, (186, 198, 214)),
        (160, 105, 80, 38, (226, 232, 240)),
        (330, 150, 115, 58, (168, 184, 204)),
        (355, 138, 72, 34, (232, 238, 246)),
        (240, 220, 90, 40, (148, 166, 188)),
    ):
        sd.ellipse((cx - rx, cy - ry, cx + rx, cy + ry), fill=col)
    state.radar.satellite_img = sat
    state.radar.satellite_at = now - 600

    # Demo 3D printer live view + Ender-3 V3 Plus telemetry
    from meteo_sk.state import PrinterStatus
    pimg = Image.new("RGB", (480, 320), (24, 28, 36))
    pd = ImageDraw.Draw(pimg)
    # Subtle workshop / print bed perspective mockup
    pd.polygon([(70, 250), (410, 250), (365, 145), (115, 145)], fill=(42, 46, 56), outline=(76, 84, 98))
    for gx in range(135, 360, 28):
        pd.line((gx, 145, gx + (gx - 240) * 0.28, 250), fill=(56, 62, 74), width=1)
    for gy in range(160, 248, 22):
        pd.line((96, gy, 384, gy), fill=(56, 62, 74), width=1)
    # Gantry & hotend
    pd.rectangle((92, 62, 388, 76), fill=(36, 40, 48), outline=(72, 80, 94))
    pd.rounded_rectangle((212, 54, 268, 122), radius=6, fill=(48, 54, 66), outline=(92, 102, 118))
    pd.polygon([(234, 122), (246, 122), (240, 138)], fill=(215, 165, 72))
    # Printed object on bed
    pd.rounded_rectangle((204, 148, 276, 212), radius=8, fill=(232, 118, 42), outline=(255, 166, 92), width=2)
    state.printer_camera.frame_img = pimg
    state.printer_camera.fps = 6.0
    state.printer_camera.status = "LIVE"
    state.printer_camera.found = True
    state.printer_status = PrinterStatus(
        online=True,
        ip="192.168.0.150",
        protocol="creality_ws",
        model="Ender-3 V3 Plus",
        state="printing",
        filename="drziak_kamery_pla_02mm",
        progress=64.0,
        time_elapsed_s=4320,
        time_left_s=2460,
        layer=84,
        total_layers=130,
        nozzle_temp=215.0,
        nozzle_target=215.0,
        bed_temp=60.0,
        bed_target=60.0,
        updated_at=now,
    )

    from meteo_sk.state import CalendarData, CalendarEvent
    now_dt = datetime.datetime.now()
    today_dt = now_dt.replace(hour=0, minute=0, second=0, microsecond=0)
    from meteo_sk.state import SpeedSample, MediaTitle
    import math
    state.net_stats = dict(status="Ukážka",online=True,ping=17.4,jitter=2.1,loss=0,uptime=99.86,
                           outages=1,down=120,observed=86000,at=now)
    state.fuel_data = [(datetime.date.today()-datetime.timedelta(weeks=11-i),
                        1.53 + math.sin(i*.65)*.05, 1.61 + math.cos(i*.83)*.08) for i in range(12)]
    state.fuel_error = "Ukážka"
    from meteo_sk.services.markets import Quote
    state.market_prices = {
        "brent": Quote(87.65, (datetime.date.today()-datetime.timedelta(days=2)).isoformat()),
        "gold": Quote(3250.42, datetime.datetime.fromtimestamp(now, datetime.timezone.utc).isoformat()),
    }
    state.market_history = {
        key:[Quote(base+amplitude*math.sin(i/15)+amplitude*0.25*math.sin(i/2),
                   (datetime.date.today()-datetime.timedelta(days=360-i)).isoformat())
             for i in range(360) if (datetime.date.today()-datetime.timedelta(days=360-i)).weekday()<5]
        for key,base,amplitude in (("brent",87.65,7.2),("gold",3250.42,435.))
    }
    state.orbit_names = ["ISS • ukážka","Starlink"]
    state.orbit_data = {"path":[((i*3.85+45)%360-180,51*math.sin(i*math.pi/46)) for i in range(101)],
                        "sun":(0,20),"home":(17.25,48.04),"distance":3344,"height":421,"speed":27581,
                        "pass":(now+4500,210,56)}
    state.internet_enabled = True
    state.upload_enabled = True
    state.internet_status = "Ukážkové údaje"
    state.speed_samples = [
        SpeedSample(now - (143 - i) * 600, 78 + 7 * math.sin(i / 4) + 4 * math.cos(i * 3)
                    - (23 if 78 <= i < 94 else 0), 67 + i % 12, 24 + math.sin(i/4)*4)
        for i in range(144)
    ]
    state.media_status = "Ukážka"
    state.media_updated = now
    state.media = (
        [MediaTitle("Interstellar", "2014", seeders=95, leechers=12, video_quality="1080p · Blu-ray · H.264",audio_quality="DTS · 5.1"), MediaTitle("Duna", "2021"),
         MediaTitle("Oppenheimer", "2023"), MediaTitle("Marťan", "2015"),
         MediaTitle("Tenet", "2020"), MediaTitle("Prvý kontakt", "2016")],
        [MediaTitle("Severance", "S02E04"), MediaTitle("The Last of Us", "S02E02"),
         MediaTitle("Slow Horses", "S04E01"), MediaTitle("Silo", "S02E08"),
         MediaTitle("Fallout", "S01E03"), MediaTitle("Dark", "S03E01")],
    )
    # Synthetic weekly chart; no IMDb/TMDB data is bundled as a real ranking.
    state.weekly_titles=[
        [MediaTitle(name,"2026",900000+i,score) for i,(name,score) in enumerate((
            ("The Silent Harbour","8.4"),("Orbit of Glass","7.9"),("Last Train Home","7.6"),
            ("Under Northern Lights","8.1"),("The Paper Moon","7.3"),("Lost in the Valley","7.0"),
            ("The Winter Atlas","7.6"),("After Midnight","8.0"),("A Place Beyond","7.4"),("Echoes of Summer","7.2")))],
        [MediaTitle(name,"2026",910000+i,score) for i,(name,score) in enumerate((
            ("City of Shadows","8.6"),("Northern Watch","8.2"),("The Glass Room","7.8"),
            ("Signals","8.0"),("Harbour Street","7.7"),("The Morning Line","7.9"),
            ("Small Worlds","8.1"),("The Long Road","7.4"),("Missing Hours","7.6"),("Blue Horizon","7.3")))]
    ]
    state.weekly_at=[now,now]
    state.weekly_status=["Ukážka","Ukážka"]
    state.weekly_configured=True
    state.calendar = CalendarData(
        configured=True,
        valid=True,
        updated_at=now - 120,
        events=[
            CalendarEvent(
                summary="Porada projekt",
                start_ts=(now_dt + datetime.timedelta(minutes=45)).timestamp(),
                end_ts=(now_dt + datetime.timedelta(minutes=105)).timestamp(),
                location="Google Meet",
                cal_idx=0,
            ),
            CalendarEvent(
                summary="Vyzdvihnúť balík AlzaBox",
                start_ts=(now_dt + datetime.timedelta(hours=3)).timestamp(),
                end_ts=(now_dt + datetime.timedelta(hours=3, minutes=30)).timestamp(),
                location="Hamuliakovo",
                cal_idx=1,
            ),
            CalendarEvent(
                summary="Servis auta – prezutie",
                start_ts=(today_dt + datetime.timedelta(days=1, hours=9, minutes=30)).timestamp(),
                end_ts=(today_dt + datetime.timedelta(days=1, hours=11)).timestamp(),
                location="Senec",
                cal_idx=0,
            ),
            CalendarEvent(
                summary="Silvester s rodinou",
                start_ts=(today_dt + datetime.timedelta(days=2)).timestamp(),
                end_ts=(today_dt + datetime.timedelta(days=3)).timestamp(),
                all_day=True,
                cal_idx=2,
            ),
            CalendarEvent(
                summary="Nový rok – štátny sviatok",
                start_ts=(today_dt + datetime.timedelta(days=3)).timestamp(),
                end_ts=(today_dt + datetime.timedelta(days=4)).timestamp(),
                all_day=True,
                cal_idx=3,
            ),
            CalendarEvent(
                summary="Zubár kontrola",
                start_ts=(today_dt + datetime.timedelta(days=5, hours=14)).timestamp(),
                end_ts=(today_dt + datetime.timedelta(days=5, hours=15)).timestamp(),
                location="Bratislava",
                cal_idx=0,
            ),
        ],
    )


def render_demo_shots(out_dir: Path, cfg) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    state = AppState()
    _populate_demo_state(state)
    ui = UIController(cfg.display, state)

    for vid in range(VIEW_COUNT):
        state.view_id = vid
        state.launcher_open = False
        img = ui.render()
        fname = out_dir / f"view_{vid:02d}_{VIEW_NAMES[vid].lower().replace(' ', '_')}.png"
        img.save(fname)
        print(f"Saved {fname}")

    state.view_id = VIEW_AIR
    for hours in (24, 168):
        state.air_history_hours = hours
        fname = out_dir / f"air_history_{hours}h.png"
        ui.render().save(fname)
        print(f"Saved {fname}")
    state.air_history_hours = 0

    state.view_id = VIEW_HOME
    state.launcher_open = True
    state.launcher_page = 0
    img = ui.render()
    fname = out_dir / "view_launcher.png"
    img.save(fname)
    print(f"Saved {fname}")


def main() -> int:
    parser = argparse.ArgumentParser(description="Meteo SK 8.0 for Raspberry Pi 3B + 3.5\" 480x320 XPT2046")
    parser.add_argument("--setup-admin", action="store_true", help="Configure protected LAN administration")
    parser.add_argument("--config", type=str, default=None, help="Path to config.json")
    parser.add_argument("--backend", choices=["auto", "fbdev", "pygame", "headless"], default=None, help="Override display backend")
    parser.add_argument("--fullscreen", action="store_true", help="Run Pygame backend in fullscreen mode")
    parser.add_argument("--view", type=int, default=None, help="Override starting view index (0..24)")
    parser.add_argument(
        "--render-demo",
        type=str,
        default=None,
        help="Render all 25 demo views + launcher to directory and exit",
    )
    args = parser.parse_args()

    from meteo_sk.config import DEFAULT_CONFIG_PATH
    config_path = Path(args.config or DEFAULT_CONFIG_PATH).resolve()
    if args.setup_admin:
        from meteo_sk.admin import setup
        setup(config_path)
        return 0
    cfg = load_config(args.config)
    if args.backend:
        cfg.display.backend = args.backend
    if args.view is not None:
        cfg.display.start_view = args.view % VIEW_COUNT
        if cfg.display.start_view not in cfg.display.views:
            cfg.display.views.append(cfg.display.start_view)

    if args.render_demo:
        render_demo_shots(Path(args.render_demo), cfg)
        return 0

    cache = LocalCache(cfg.cache_path)
    state = AppState(
        start_view=cfg.display.start_view % VIEW_COUNT,
        start_anim=cfg.display.start_animation,
        start_auto_cycle=cfg.display.start_auto_cycle,
    )
    from meteo_sk.services.frame import PhotoFrame
    state.frame = PhotoFrame(config_path.parent)
    state.auto_cycle_next = time.monotonic() + float(cfg.display.auto_cycle_sec)
    state.brightness_pct = cfg.display.day_brightness

    display = create_display(cfg.display, fullscreen=args.fullscreen)
    is_pygame = isinstance(display, PygameDisplay)
    touch = TouchManager(cfg.touch, width=cfg.display.width, height=cfg.display.height, use_pygame=is_pygame)
    ui = UIController(cfg.display, state, config_path=config_path)
    scheduler = ServiceScheduler(cfg, cache, state)

    running = True

    def _handle_sig(_sig, _frame):
        nonlocal running
        running = False

    signal.signal(signal.SIGINT, _handle_sig)
    signal.signal(signal.SIGTERM, _handle_sig)

    touch.start()
    scheduler.start()
    from meteo_sk import updates
    updates.start(config_path,state)
    check_ready = time.monotonic()+30
    if cfg.admin.enabled:
        from meteo_sk.admin import start
        start(config_path, cfg, state)
    if state.view_id == VIEW_CAMERA:
        state.cam_wake.set()
    elif state.view_id == VIEW_PRINTER_CAM:
        state.printer_cam_wake.set()

    last_gen = -1
    last_sec = -1
    last_br = -1
    next_flight_anim = 0.0
    next_spotify_anim = 0.0
    next_radar_frame = 0.0
    target_dt = 1.0 / max(5, min(30, cfg.display.fps))

    try:
        while running and not state.restart.is_set() and not state.update_restart.is_set():
            loop_t0 = time.monotonic()

            if is_pygame and not touch.poll_pygame():
                break

            events = touch.drain_events()
            remote = ui.handle_inputs(events)
            dirty, br = ui.tick()
            if remote is not None:
                dirty = True
            if br != last_br:
                display.set_backlight(br)
                last_br = br
                dirty = True

            now_sec = int(time.time())
            with state.lock:
                vid = state.view_id
                launcher = state.launcher_open
                gen = state.generation
                rad_n = len(state.radar.precip_frames if state.radar_product == "precip" else state.radar.frames)
                rad_play = state.radar_play
                spt_play = state.spotify.active and state.spotify.playing

            if gen != last_gen:
                dirty = True
            if not launcher and vid in (VIEW_CAMERA, VIEW_PRINTER_CAM, VIEW_CLOCK, VIEW_WEATHER, VIEW_ORBIT, VIEW_HOME) and now_sec != last_sec:
                dirty = True
            if (launcher or vid in (VIEW_CALENDAR, VIEW_INTERNET, VIEW_TRAFFIC, VIEW_TONIGHT, VIEW_RELEASES)) and (now_sec // 60) != (last_sec // 60):
                dirty = True
            if not launcher and vid == VIEW_FLIGHTS and loop_t0 >= next_flight_anim:
                with state.lock:
                    state.flights.sweep_deg = (state.flights.sweep_deg + 8) % 360
                next_flight_anim = loop_t0 + 0.14
                dirty = True
            if not launcher and vid == VIEW_SPOTIFY and spt_play and loop_t0 >= next_spotify_anim:
                next_spotify_anim = loop_t0 + 0.35
                dirty = True
            if not launcher and vid in (VIEW_RADAR_SK, VIEW_RADAR_LOCAL) and rad_play and rad_n > 1 and loop_t0 >= next_radar_frame:
                with state.lock:
                    cur = min(state.radar_frame_idx,rad_n-1)
                    nxt = cur - 1 if cur > 0 else (rad_n - 1)
                    state.radar_frame_idx = nxt
                next_radar_frame = loop_t0 + (1.3 if nxt == 0 else 0.65)
                dirty = True

            if dirty:
                frame = ui.render()
                display.present(frame, brightness_pct=br)
                if cfg.admin.enabled:
                    ui.publish_screen(frame, interacted=bool(events) or remote is not None)
                    if remote is not None:
                        remote.set_result(True)
                last_gen = gen
                last_sec = now_sec

            if check_ready and last_gen >= 0 and loop_t0 >= check_ready and (not cfg.admin.enabled or state.admin_ready.is_set()):
                updates.ready()
                check_ready = None
            elapsed = time.monotonic() - loop_t0
            sleep_t = target_dt - elapsed
            if sleep_t > 0.002:
                time.sleep(sleep_t)
    finally:
        scheduler.stop()
        touch.stop()
        display.close()
    if state.restart.is_set():
        os.execv(sys.executable, [sys.executable, *sys.argv])
    return 0


if __name__ == "__main__":
    sys.exit(main())
