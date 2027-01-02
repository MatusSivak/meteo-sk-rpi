"""Thread-safe shared application state for all 25 Meteo SK views."""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

from PIL import Image
from .constants import VIEW_HOME
from .services.frame import PhotoFrame


@dataclass
class HourSlot:
    hour: int = 0
    temp: float = 0.0
    rain_prob: int = 0
    rain_mm: float = 0.0
    wmo: int = 0


@dataclass
class DaySlot:
    wday: int = 0  # Python weekday 0=Mon..6=Sun
    date_str: str = ""
    t_min: float = 0.0
    t_max: float = 0.0
    rain_prob: int = 0
    wmo: int = 0


@dataclass
class ForecastData:
    valid: bool = False
    updated_at: float = 0.0
    temp: float = 0.0
    feels_like: float = 0.0
    humidity: int = 0
    wind_kmh: float = 0.0
    wind_deg: int = 0
    pressure: int = 1013
    pressure_trend: int = 0      # -1=falling, 0=steady, +1=rising
    pressure_delta: float = 0.0
    rain_mm: float = 0.0
    wmo: int = 0
    is_day: bool = True
    sunrise: str = "--:--"
    sunset: str = "--:--"
    sunrise_min: int = 0
    sunset_min: int = 0
    hours: list[HourSlot] = field(default_factory=list)
    days: list[DaySlot] = field(default_factory=list)
    error: str = ""


@dataclass(frozen=True)
class AirHour:
    """One hourly CAMS model value, with unavailable measurements kept as None."""
    stamp: int
    aqi: float | None = None
    pm25: float | None = None
    pm10: float | None = None


@dataclass
class AirData:
    valid: bool = False
    updated_at: float = 0.0
    aqi: int = 0
    pm25: float = 0.0
    pm10: float = 0.0
    uv: float = 0.0
    o3: float = 0.0
    no2: float = 0.0
    pollen_max: int = 0
    pollen_kind: int = 0  # 0=none, 1=alder, 2=birch, 3=grass, 4=ragweed
    error: str = ""
    history: list[AirHour] = field(default_factory=list)
    history_end: int = 0
    timezone: str = "Europe/Bratislava"


@dataclass
class AlertData:
    valid: bool = False
    level: int = 0  # 0=none, 1=yellow, 2=orange, 3=red
    event: str = ""
    until: str = ""
    updated_at: float = 0.0


@dataclass
class WasteEvent:
    day_num: int = 0
    kind: int = 0  # 0=ZKO, 1=Plasty, 2=Papier, 3=BIO, 4=Sklo
    day: int = 1
    month: int = 1
    year: int = 2026
    py_wday: int = 0
    from_live: bool = False


@dataclass
class WasteData:
    live_synced: bool = False
    zko_28d: bool = False
    events: list[WasteEvent] = field(default_factory=list)
    updated_at: float = 0.0


@dataclass
class Flight:
    call: str = ""
    aircraft_type: str = ""
    lat: float = 0.0
    lon: float = 0.0
    alt_m: int = 0
    speed_kmh: int = 0
    heading: int | None = None
    vrate_ms: float = 0.0
    dist_km: float = 0.0
    squawk: int = 0
    on_ground: bool = False
    emergency: bool = False
    # True only for actual ADS-B flight identifiers, not registration/hex fallbacks.
    route_callsign: str = ""
    heading_source: str = "track"  # track or true_heading; None heading = unavailable
    icao: str = ""
    position_at: float | None = None  # monotonic observation timestamp (not app render time)
    position_age_known: bool = False
    registration: str = ""


@dataclass
class RouteInfo:
    call: str = ""
    origin: str = ""
    dest: str = ""
    airline: str = ""
    found: bool = False
    fetched_at: float = 0.0
    origin_coords: tuple[float, float] | None = None
    dest_coords: tuple[float, float] | None = None
    via_airport: bool = False


@dataclass
class FlightData:
    valid: bool = False
    updated_at: float = 0.0
    range_idx: int = 1  # 0=30km, 1=60km, 2=120km
    total_seen: int = 0
    aircraft: list[Flight] = field(default_factory=list)
    locked_call: str = ""
    focus_idx: int = -1
    route_cache: dict[str, RouteInfo] = field(default_factory=dict)
    route_req_call: str = ""
    # Actual ADS-B position samples, keyed by ICAO transponder address.
    tracks: dict[str, list[tuple[float, float, float]]] = field(default_factory=dict)
    # Explicitly selected aircraft photos, bounded ephemeral memory only.
    photos: dict = field(default_factory=dict)
    photo_queue: dict = field(default_factory=dict)
    photo_full_key: str = ""
    sweep_deg: int = 42
    error: str = ""


@dataclass
class RadarFrame:
    stamp: float = 0.0
    filename: str = ""
    image_sk: Image.Image | None = None      # Pre-rendered/cropped RGBA echo layer for SK
    image_local: Image.Image | None = None   # Pre-rendered/cropped RGBA echo layer for local
    raw_png: Image.Image | None = None       # Original 800x550 decoded RGBA radar overlay
    strikes: list[tuple[float, float]] | None = None  # lon, lat. None indicates no matching product.


@dataclass
class RadarData:
    frames: list[RadarFrame] = field(default_factory=list)  # newest first (index 0)
    precip_frames: list[RadarFrame] = field(default_factory=list)  # rolling 1h amount, newest first
    precip_error: str = ""
    loading_history: bool = False
    rain_near: bool = False
    error: str = ""
    history_error: str = ""
    satellite_img: Image.Image | None = None
    satellite_at: float = 0.0
    satellite_error: str = ""


@dataclass
class TapoPlug:
    ip: str = ""
    name: str = ""
    model: str = ""
    mac: str = ""
    online: bool = False
    is_on: bool = False
    has_power: bool = False
    power_probed: bool = False
    power_mw: int = 0
    today_wh: int = 0
    pending_cmd: bool = False
    target_on: bool = False


@dataclass
class TapoState:
    auth_ready: bool = False
    scanned: bool = False
    scanning: bool = False
    status: str = "Čakám na sieť..."
    plugs: list[TapoPlug] = field(default_factory=list)


@dataclass
class SpotifyState:
    configured: bool = False
    has_token: bool = False
    active: bool = False
    playing: bool = False
    shuffle: bool = False
    volume: int = -1
    progress_ms: int = 0
    duration_ms: int = 0
    sync_ts: float = 0.0
    track: str = ""
    artist: str = ""
    album: str = ""
    device: str = ""
    cover_url: str = ""
    cover_img: Image.Image | None = None
    status: str = "Pripájam Spotify..."
    pending_cmd: str = ""       # "", "play", "pause", "next", "prev", "volume", "shuffle"
    target_vol: int = 50
    target_shuffle: bool = False


@dataclass
class CameraState:
    found: bool = False
    is_mjpeg: bool = False
    ip: str = ""
    port: int = 80
    path: str = ""
    status: str = "Pripájam kameru..."
    fps: float = 0.0
    frame_count: int = 0
    last_frame_ts: float = 0.0
    frame_img: Image.Image | None = None
    portal_frame_img: Image.Image | None = None # Original mobile frame, bounded to actual Full HD
    raw_size: tuple[int, int] = (0, 0)


@dataclass
class PrinterStatus:
    online: bool = False
    ip: str = ""
    protocol: str = ""          # "creality_ws" or "moonraker"
    model: str = "Ender-3 V3 Plus"
    state: str = "offline"      # "offline", "idle", "preparing", "printing", "paused", "complete", "error"
    filename: str = ""
    progress: float = 0.0       # 0.0 .. 100.0 %
    time_elapsed_s: int = 0
    time_left_s: int = 0
    layer: int = 0
    total_layers: int = 0
    layer_updated_at: float = 0.0  # independent freshness, zero means unsupported
    nozzle_temp: float = 0.0
    nozzle_target: float = 0.0
    bed_temp: float = 0.0
    bed_target: float = 0.0
    updated_at: float = 0.0
    status_note: str = ""


@dataclass
class CalendarEvent:
    summary: str
    start_ts: float             # Unix timestamp (local start)
    end_ts: float               # Unix timestamp (local end)
    all_day: bool = False
    location: str = ""
    cal_idx: int = 0            # Index into calendar.ical_urls for distinct color stripes
    cal_name: str = ""


@dataclass
class CalendarData:
    configured: bool = False
    valid: bool = False
    events: list[CalendarEvent] = field(default_factory=list)
    updated_at: float = 0.0
    error: str = ""


@dataclass(frozen=True)
class MediaTitle:
    title: str
    detail: str = ""
    tmdb_id: int = 0
    rating: str = ""
    original_title: str = ""
    seeders: int | None = None
    leechers: int | None = None
    video_quality: str = ""
    audio_quality: str = ""


@dataclass(frozen=True)
class SpeedSample:
    at: float
    mbps: float | None
    ttfb: int | None
    upload: float | None = None


class AppState:
    """Central thread-safe container shared between UI thread and background services."""

    def __init__(self, start_view: int = VIEW_HOME, start_anim: bool = True, start_auto_cycle: bool = False):
        self.lock = threading.RLock()
        self.generation: int = 0

        # Location
        self.place_name: str = "Hamuliakovo"
        self.district_name: str = "Senec"
        self.home_lat: float = 48.0439
        self.home_lon: float = 17.2533
        self.located: bool = False
        self.place_issue: str = ""

        # Navigation & UI state
        self.view_id: int = start_view
        self.launcher_open: bool = False
        self.camera_fullscreen: bool = False
        from .services.chess_puzzle import Session
        self.chess = Session()
        from .services.sokoban import Session as SokobanSession
        self.sokoban = SokobanSession()
        from .services.parking import Session as ParkingSession
        self.parking = ParkingSession()
        from .services.hashi import Session as HashiSession
        self.hashi = HashiSession()
        from .services.nonogram import Session as NonogramSession
        self.nonogram = NonogramSession()
        self.chess_wake = threading.Event()
        self.bgg_lists = [[], []]
        self.bgg_games = {}
        self.bgg_covers = {}
        self.bgg_configured = False
        self.bgg_status = "Nastav BGG token"
        self.bgg_at = 0.
        self.bgg_hot_manual = False
        self.bgg_imported_at = 0.
        self.bgg_tab = self.bgg_page = 0
        self.bgg_selected = None
        self.bgg_source_qr = False
        self.bgg_detail_page = 0
        self.bgg_pending = set()
        self.bgg_wake = threading.Event()
        self.ihrysko_items = []
        self.ihrysko_covers = {}
        self.ihrysko_at = 0.
        self.ihrysko_status = "Načítavam novinky…"
        self.ihrysko_page = 0
        self.ihrysko_selected = None
        self.ihrysko_qr = False
        self.home_priority_index = 0
        self.home_priority_key = ()
        self.air_history_hours: int = 0  # 0=current overview, 24 or 168=history
        self.radar_play: bool = start_anim
        self.radar_product: str = "cmax"
        self.radar_frame_idx: int = 0
        self.radar_selected_stamp: float | None = None
        self.chart_selection: dict[str, float] = {}
        self.auto_cycle: bool = start_auto_cycle
        self.auto_cycle_next: float = time.monotonic() + 18.0
        self.auto_pause_until: float = 0.0
        self.night_dimmed: bool = False
        self.brightness_pct: int = 100
        self.wake_until: float = 0.0
        self.status_msg: str = "Inicializácia..."
        self.net_online: bool = True

        # Signals to background workers
        self.force_refresh = threading.Event()
        self.force_cam_rescan = threading.Event()
        self.cam_wake = threading.Event()
        self.force_printer_cam_reconnect = threading.Event()
        self.printer_cam_wake = threading.Event()
        self.force_flight_refresh = threading.Event()
        self.force_tapo_refresh = threading.Event()
        self.force_tapo_rescan = threading.Event()
        self.tapo_cmd_event = threading.Event()
        self.force_spotify_refresh = threading.Event()
        self.spotify_cmd_event = threading.Event()
        self.force_waste_refresh = threading.Event()
        self.force_calendar_refresh = threading.Event()
        self.force_media = threading.Event()
        self.force_fuel = threading.Event()
        self.lightning_wake = threading.Event()
        self.show_lightning = True
        self.notices = []
        self.inbox_page = 0
        self.traffic_wake = threading.Event()
        self.traffic_tab = 1  # Show driving times first, including offline estimates.
        from .config import TrafficConfig
        self.commute = TrafficConfig()
        self.traffic_used = 0
        self.traffic_page = 0
        self.road_reports = []
        self.roads_at = 0
        self.roads_error = ""
        self.routes = {}
        self.routes_error = ""
        self.has_routing = False
        self.releases_wake = threading.Event()
        self.release_tab = 0
        self.release_page = 0
        self.releases = [[], []]
        self.release_errors = ["", ""]
        self.release_times = [0, 0]
        self.tonight = [[], []]
        self.tonight_notes = ["Načítavam…", "Načítavam…"]
        self.tonight_tab = self.tonight_page = 0
        self.tonight_wake = threading.Event()
        self.tv_programmes = {}
        self.tv_ratings = {}
        self.tv_at = 0.0
        self.tv_error = ""
        self.tv_group = self.tv_page = 0
        self.tv_selected = None
        self.frame = PhotoFrame()
        self.pending_app = None
        self.portal_until: dict[int, float] = {}
        self.dynamic_home = True
        self.info_card = None
        self.demo = False
        self.orbit_wake = threading.Event()
        self.detail_wake = threading.Event()
        self.restart = threading.Event()
        self.update_restart = threading.Event()
        self.admin_ready = threading.Event()
        self.screen = None
        self.screen_id = 0  # Changes on every presented frame, including animations.
        self.controls_id = 0  # Changes when the targets for a touch change.
        self.pending_touch = None
        self.launcher_page = 0
        self.orbit_ready = False
        self.orbit_index = 0
        self.orbit_names = ["ISS"]
        self.orbit_data = None
        self.orbit_message = "Načítavam dráhu…"
        self.fuel_data = []
        self.fuel_error = ""
        self.fuel_weeks = 12
        self.market_prices = {}
        self.market_errors = {}
        self.market_history = {}
        self.market_history_errors = {}
        self.market_selected = None
        self.market_days = 90
        self.detail_request = None
        self.detail_data = None
        self.detail_page = 0
        self.previous_chart = None
        self.net_stats = {}
        self.net_page = 0
        self.measure_now = threading.Event()
        self.stop_event = threading.Event()

        # Domain states
        self.forecast = ForecastData()
        self.air = AirData()
        self.alert = AlertData()
        self.waste = WasteData()
        self.calendar = CalendarData()
        self.media: tuple[list[MediaTitle], list[MediaTitle]] = ([], [])
        self.media_tab = 0
        self.media_weekly = False
        self.media_weekly_qr = False
        self.weekly_titles = [[], []]
        self.weekly_at = [0., 0.]
        self.weekly_status = ["Načítavam…", "Načítavam…"]
        self.weekly_configured = False
        self.weekly_last_request = -3600.
        self.weekly_wake = threading.Event()
        self.media_page = 0
        self.media_updated = 0.0
        self.media_status = "Načítavam…"
        self.speed_samples: list[SpeedSample] = []
        self.internet_enabled = False
        self.upload_enabled = False
        self.internet_interval = 600
        self.internet_hours = 24
        self.internet_status = "Meranie vypnuté"
        self.measuring = False
        self.flights = FlightData()
        self.radar = RadarData()
        self.tapo = TapoState()
        self.spotify = SpotifyState()
        self.camera = CameraState()
        self.printer_camera = CameraState(status="Pripájam Xiaomi C100...")
        self.printer_camera_name: str = "3D Tlačiareň"
        self.printer_status = PrinterStatus()
        from .services.timelapse import Recorder
        self.timelapse = Recorder()
        from .services.lan import Inventory
        self.lan = Inventory()
        self.lan_selected = None
        from .services.comics import Reader
        self.comics = Reader()
        self.comic_source = 0
        self.comic_id = None
        self.comic_zoom = -1
        self.comic_qr = False
        self.timelapse_capture_until = 0.
        self.timelapse_native_frame = None
        self.timelapse_native_ts = 0.

        # Interactive hit targets populated by flight renderer for tap-to-lock
        self.flight_screen_pts: list[tuple[int, int, int]] = []  # (idx, sx, sy)

    def viewing(self, view: int) -> bool:
        """On-demand workers also serve a portal tab while it keeps polling."""
        with self.lock:
            return ((self.view_id == view and not self.launcher_open)
                    or self.portal_until.get(view, 0) > time.monotonic())

    def bump(self) -> None:
        with self.lock:
            self.generation += 1

    def set_status(self, msg: str) -> None:
        with self.lock:
            self.status_msg = msg
            self.generation += 1
