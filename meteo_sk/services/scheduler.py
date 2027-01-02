"""Multi-threaded background service scheduler for Raspberry Pi 3B."""

from __future__ import annotations

from pathlib import Path
import threading
import time

from ..config import AppConfig, LocalCache
from ..constants import VIEW_FLIGHTS, VIEW_BGG, VIEW_CHESS, VIEW_SOKOBAN, VIEW_LAN, VIEW_COMICS, VIEW_MEDIA, VIEW_TV, VIEW_PARKING, VIEW_HASHI, VIEW_NONOGRAM, DEFAULT_ORDER
from .ihrysko import run as run_ihrysko
from .chess_puzzle import run as run_chess
from .timelapse import run as run_timelapse, run_encoder
from .lan import run as run_lan
from .comics import run as run_comics
from .weekly import run as run_weekly
from .tvguide import run as run_tvguide
from ..state import AppState
from .camera import CameraWorker
from .calendar import refresh_calendar
from .flights import fetch_flight_route, next_route_request, refresh_flights
from .flight_photos import run as run_flight_photos
from .printer_camera import PrinterCameraWorker
from .printer_telemetry import PrinterTelemetryWorker
from .shmu import refresh_alerts, refresh_radar, refresh_satellite, run_precip
from .spotify import SpotifyWorker
from .tapo import TapoWorker
from .media import run_media
from .cinema import run_details
from .tonight import run_tonight
from .orbit import run_orbit
from .fuel import run_fuel
from .markets import run_markets
from .local_info import run_releases
from .commute import run_traffic
from .notifications import run_notifications
from .lightning import run_lightning
from .connectivity import run_connectivity
from .internet import run_internet
from .waste import rebuild_waste_offline, refresh_waste
from .weather import init_location, refresh_air, refresh_forecast, resolve_place_shmu


class ServiceScheduler:
    """Starts and coordinates all background workers without blocking the UI or each other."""

    def __init__(self, cfg: AppConfig, cache: LocalCache, state: AppState):
        self.cfg = cfg
        self.cache = cache
        self.state = state
        self.camera_worker = CameraWorker(cfg.camera, cache, state)
        self.printer_camera_worker = PrinterCameraWorker(cfg.printer_camera, state)
        self.printer_telemetry_worker = PrinterTelemetryWorker(cfg.printer_camera, cache, state)
        self.tapo_worker = TapoWorker(cfg.tapo, cache, state)
        self.spotify_worker = SpotifyWorker(cfg.spotify, cache, state)
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        self.state.commute = self.cfg.traffic
        init_location(self.cfg.location, self.state)
        with self.state.lock:
            self.state.waste.zko_28d = self.cfg.waste.zko_28d
            self.state.calendar.configured = bool(self.cfg.calendar.ical_urls)
        rebuild_waste_offline(self.state)

        workers = [
            ("meteo-core", self._meteo_loop),
            ("precip-1h", lambda: run_precip(self.state)),
            ("linet", lambda: run_lightning(self.state)),
            ("notifications", lambda: run_notifications(self.state)),
            ("traffic", lambda: run_traffic(self.cfg.traffic, self.state, Path(self.cfg.cache_path).with_name(".tomtom-usage.json"))),
            ("tonight", lambda: run_tonight(self.cfg.media, self.state)),
            ("releases", lambda: run_releases(self.state)),
            ("orbit", lambda: run_orbit(self.cfg.orbit, self.state)),
            ("fuel", lambda: run_fuel(self.state)),
            ("markets", lambda: run_markets(self.state)),
            ("flights-adsb", self._flight_loop),
            ("flight-routes", self._flight_route_loop),
            ("flight-photo", lambda: run_flight_photos(self.state)),
            ("ip-camera", self.camera_worker.run_forever),
            ("printer-camera", self.printer_camera_worker.run_forever),
            ("printer-telemetry", self.printer_telemetry_worker.run_forever),
            ("tapo-klap", self.tapo_worker.run_forever),
            ("spotify-api", self.spotify_worker.run_forever),
        ]
        self.state.timelapse.attach(Path(self.cfg.cache_path).with_name(".timelapse"), self.cfg.printer_camera.timelapse_enabled)
        workers.extend([("timelapse-capture", lambda: run_timelapse(self.state,self.state.timelapse)),
                        ("timelapse-encode", lambda: run_encoder(self.state,self.state.timelapse))])
        if VIEW_TV in (self.cfg.display.views or DEFAULT_ORDER):
            workers.append(("tv-guide", lambda: run_tvguide(self.state,self.cfg.media.tmdb_key)))
        if VIEW_COMICS in (self.cfg.display.views or DEFAULT_ORDER):
            workers.append(("comics", lambda: run_comics(self.state, Path(self.cfg.cache_path).with_name(".comic-notices.json"))))
        if VIEW_LAN in (self.cfg.display.views or DEFAULT_ORDER):
            self.state.lan.attach(Path(self.cfg.cache_path).with_name(".lan-radar.json"), self.cfg.lan.enabled)
            workers.append(("lan-radar", lambda: run_lan(self.state)))
        if VIEW_SOKOBAN in (self.cfg.display.views or DEFAULT_ORDER):
            with self.state.lock:
                self.state.sokoban.attach(Path(self.cfg.cache_path).with_name(".sokoban-daily.json"))
        if VIEW_PARKING in (self.cfg.display.views or DEFAULT_ORDER):
            with self.state.lock:
                self.state.parking.attach(Path(self.cfg.cache_path).with_name(".parking-daily.json"))
        if VIEW_HASHI in (self.cfg.display.views or DEFAULT_ORDER):
            with self.state.lock:
                self.state.hashi.attach(Path(self.cfg.cache_path).with_name(".hashi-daily.json"))
        if VIEW_NONOGRAM in (self.cfg.display.views or DEFAULT_ORDER):
            with self.state.lock:
                self.state.nonogram.attach(Path(self.cfg.cache_path).with_name(".nonogram-daily.json"))
        if VIEW_CHESS in (self.cfg.display.views or DEFAULT_ORDER):
            workers.append(("daily-chess", lambda: run_chess(self.state, Path(self.cfg.cache_path).with_name(".chess-daily.json"))))
        if VIEW_BGG in (self.cfg.display.views or DEFAULT_ORDER):
            workers.append(("ihrysko-news", lambda: run_ihrysko(self.state)))
        if self.cfg.internet.enabled is True:
            self.state.internet_enabled = True
            self.state.upload_enabled = bool(self.cfg.internet.upload_mib)
            minutes = self.cfg.internet.interval_minutes
            self.state.internet_interval = 60 * (minutes if type(minutes) is int and 1 <= minutes <= 1440 else 10)
            self.state.internet_status = "Načítavam…"
            path = Path(self.cfg.cache_path).with_name(".internet.sqlite3")
            workers.append(("connectivity", lambda: run_connectivity(self.state, path)))
            workers.append(("internet", lambda: run_internet(self.cfg.internet, self.state, path)))
        if VIEW_MEDIA in (self.cfg.display.views or DEFAULT_ORDER):
            workers.append(("weekly-top10", lambda: run_weekly(self.cfg.media,self.state)))
            workers.append(("details", lambda: run_details(self.cfg.media,self.state)))
        if self.cfg.media.enabled is True:
            workers.append(("media", lambda: run_media(self.cfg.media, self.state, Path(self.cfg.cache_path))))

        else:
            self.state.media_status = "Prehľad je vypnutý"
        for name, target in workers:
            t = threading.Thread(target=target, name=name, daemon=True)
            t.start()
            self._threads.append(t)

    def stop(self) -> None:
        self.state.stop_event.set()
        self.state.bgg_wake.set()
        self.state.chess_wake.set()
        self.state.timelapse.ready.set()
        self.state.lan.wake.set()
        self.state.comics.wake.set()
        self.state.measure_now.set()
        self.state.force_media.set()
        self.state.weekly_wake.set()
        self.state.force_fuel.set()
        self.state.lightning_wake.set()
        self.state.tonight_wake.set()
        self.state.releases_wake.set()
        self.state.traffic_wake.set()
        self.state.orbit_wake.set()
        self.state.detail_wake.set()
        self.state.cam_wake.set()
        self.state.printer_cam_wake.set()
        self.state.tapo_cmd_event.set()
        self.state.spotify_cmd_event.set()
        self.state.force_refresh.set()
        self.state.force_calendar_refresh.set()
        self.state.force_flight_refresh.set()

    def _meteo_loop(self) -> None:
        due_wx = 0.0
        due_air = 0.0
        due_alert = 0.0
        due_waste = 0.0
        due_cal = 0.0
        due_radar = 0.0
        due_sat = 0.0

        while not self.state.stop_event.is_set():
            now = time.monotonic()
            manual = self.state.force_refresh.is_set()
            if manual:
                self.state.force_refresh.clear()

            if not self.state.located and (self.cfg.location.lat == 0.0 and self.cfg.location.lon == 0.0):
                self.state.set_status("Hľadám obec...")
                resolve_place_shmu(self.cfg.location, self.state)

            if manual or now >= due_wx:
                self.state.set_status("Načítavam počasie...")
                ok = refresh_forecast(self.state)
                due_wx = time.monotonic() + (60 * self.cfg.weather.interval_minutes if ok else 60.0)

            if manual or self.state.force_calendar_refresh.is_set() or now >= due_cal:
                self.state.force_calendar_refresh.clear()
                if self.cfg.calendar.ical_urls:
                    self.state.set_status("Načítavam kalendár...")
                ok = refresh_calendar(self.cfg.calendar, self.state)
                due_cal = time.monotonic() + (600.0 if ok else 90.0)

            if manual or self.state.force_waste_refresh.is_set() or now >= due_waste:
                self.state.force_waste_refresh.clear()
                self.state.set_status("Načítavam odpad...")
                refresh_waste(self.state)
                due_waste = time.monotonic() + 21600.0

            if manual or now >= due_alert:
                self.state.set_status("Načítavam výstrahy SHMÚ...")
                ok = refresh_alerts(self.state)
                due_alert = time.monotonic() + (900.0 if ok else 180.0)

            if manual or now >= due_air:
                self.state.set_status("Načítavam ovzdušie...")
                ok = refresh_air(self.state)
                due_air = time.monotonic() + (1800.0 if ok else 90.0)

            if manual or now >= due_radar:
                self.state.set_status("Načítavam radar SHMÚ...")
                ok = refresh_radar(self.state)
                due_radar = time.monotonic() + (180.0 if ok else 60.0)

            if manual or now >= due_sat:
                self.state.set_status("Načítavam družicu...")
                ok = refresh_satellite(self.state)
                due_sat = time.monotonic() + (600.0 if ok else 90.0)

            self.state.set_status("OK")

            # Wait up to 2.5s or wake immediately on manual refresh/waste/calendar trigger
            for _ in range(10):
                if (
                    self.state.stop_event.is_set()
                    or self.state.force_refresh.is_set()
                    or self.state.force_waste_refresh.is_set()
                    or self.state.force_calendar_refresh.is_set()
                ):
                    break
                time.sleep(0.25)

    def _flight_loop(self) -> None:
        next_poll = 0.0
        while not self.state.stop_event.is_set():
            on_view = self.state.viewing(VIEW_FLIGHTS)
            force = self.state.force_flight_refresh.is_set()
            now = time.monotonic()
            if force or now >= next_poll:
                self.state.force_flight_refresh.clear()
                ok = refresh_flights(self.state)
                # Keep a rolling observed trail ready while flight radar is enabled.
                # 45s cadence stays below the 60s discontinuity cutoff.
                enabled = VIEW_FLIGHTS in (self.cfg.display.views or DEFAULT_ORDER)
                interval = (12.0 if ok else 20.0) if on_view else ((45.0 if enabled else 300.0) if ok else 60.0)
                next_poll = time.monotonic() + interval
            self.state.force_flight_refresh.wait(timeout=0.3)

    def _flight_route_loop(self) -> None:
        # Slow route lookups must not block live ADS-B position refreshes.
        # At most one request per second and only while a flight view is open.
        while not self.state.stop_event.is_set():
            call = next_route_request(self.state) if self.state.viewing(VIEW_FLIGHTS) else ""
            if call:
                fetch_flight_route(self.state, call)
            self.state.stop_event.wait(1.0 if call else 0.5)
