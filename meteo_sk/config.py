"""Configuration management and persistent local cache (replaces ESP32 NVS Preferences)."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


DATA_DIR = Path(os.environ.get("METEO_DATA_DIR", Path(__file__).resolve().parent.parent))
DEFAULT_CONFIG_PATH = DATA_DIR / "config.json"
DEFAULT_CACHE_PATH = DATA_DIR / ".meteo_cache.json"
DEFAULT_CALIB_PATH = DATA_DIR / "touch_calibration.json"


@dataclass
class LocationConfig:
    place: str = "Hamuliakovo"
    district: str = "Senec"
    lat: float = 0.0
    lon: float = 0.0


@dataclass
class CameraConfig:
    user: str = "admin"
    password: str = ""
    ip: str = "192.168.0.123"
    port: int = 80
    channel: int = 102
    switch_sub_to_mjpeg: bool = True


@dataclass
class PrinterCameraConfig:
    name: str = "3D Tlačiareň"
    stream_url: str = "rtsp://127.0.0.1:8554/printer"  # go2rtc Xiaomi C100 RTSP or HTTP MJPEG/JPEG URL
    timelapse_stream_url: str = ""  # optional separate native-resolution RTSP/JPEG source
    timelapse_enabled: bool = False  # opt-in: records only during confirmed prints
    fps: int = 6
    rotate: int = 0          # 0, 90, 180, 270
    printer_ip: str = ""     # "" = auto-discover Creality (:9999) or Moonraker (:7125) on LAN
    printer_port: int = 0    # 0 = auto (tries 9999 Creality WS, then 7125 Moonraker)
    printer_type: str = "auto"  # "auto", "creality", "moonraker"


@dataclass
class TapoConfig:
    email: str = ""
    password: str = ""
    plug_ips: list[str] = field(default_factory=list)


@dataclass
class SpotifyConfig:
    client_id: str = ""
    client_secret: str = ""
    refresh_token: str = ""


@dataclass
class WasteConfig:
    zko_28d: bool = False


@dataclass
class CalendarConfig:
    ical_urls: list[str] = field(default_factory=list)  # One or more Google Calendar secret iCal (.ics) URLs
    days_ahead: int = 7
    timezone: str = "Europe/Bratislava"


@dataclass
class TrafficConfig:
    tomtom_key: str = ""
    destination: str = "Bratislava"
    arrival: str = "09:00"
    buffer: int = 5
    plan: bool = True


@dataclass
class MediaConfig:
    enabled: bool = True
    base_url: str = "https://piratebay.party"
    tmdb_key: str = ""
    genre: int = 0
    min_rating: int = 7
    shows: list[dict] = field(default_factory=list)
    interval_minutes: int = 30


@dataclass
class BoardGamesConfig:
    token: str = ""
    bestsellers: str = ""
    imported_at: float = 0.0
    hotness: str = ""
    hotness_imported_at: float = 0.0


@dataclass
class OrbitConfig:
    starlink_ids: list[int] = field(default_factory=lambda: [44714, 44718])


@dataclass
class WeatherConfig:
    interval_minutes: int = 15



@dataclass
class LanConfig:
    enabled: bool = False  # opt-in: only the user’s own directly attached LAN


@dataclass
class InternetConfig:
    enabled: bool = True
    interval_minutes: int = 10
    size_mib: int = 16
    upload_mib: int = 2


@dataclass
class DisplayConfig:
    backend: str = "auto"           # "auto", "fbdev", "pygame", "headless"
    fb_device: str = "auto"         # "auto" (/dev/fb1 -> /dev/fb0) or explicit e.g. "/dev/fb1"
    width: int = 480
    height: int = 320
    rotation: int = 0               # 0, 90, 180, 270
    start_view: int = 19            # Domov
    views: list[int] | None = None
    favorites: list[int] | None = None
    menu_version: int = 1
    dynamic_home: bool = True
    start_apps: bool = False
    start_animation: bool = True
    start_auto_cycle: bool = False
    auto_cycle_sec: int = 18
    auto_night_dim: bool = True
    day_brightness: int = 100       # 0..100 %
    night_brightness: int = 24      # 0..100 %
    backlight_gpio: int = -1        # Optional GPIO BCM pin (e.g. 18) for hardware PWM backlight; -1 = software/sysfs
    fps: int = 15


@dataclass
class TouchConfig:
    device: str = "auto"            # "auto", "spidev", "/dev/spidev0.1", or "/dev/input/eventX"
    calibration_file: str = str(DEFAULT_CALIB_PATH)
    swap_xy: bool = True            # Common for 3.5" XPT2046 in 480x320 landscape
    invert_x: bool = False
    invert_y: bool = True
    min_x: int = 200
    max_x: int = 3900
    min_y: int = 200
    max_y: int = 3900


@dataclass
class UpdateConfig:
    automatic: bool = False


@dataclass
class AdminConfig:
    enabled: bool = False
    port: int = 8080


@dataclass
class AppConfig:
    boardgames: BoardGamesConfig = field(default_factory=BoardGamesConfig)
    updates: UpdateConfig = field(default_factory=UpdateConfig)
    admin: AdminConfig = field(default_factory=AdminConfig)
    location: LocationConfig = field(default_factory=LocationConfig)
    camera: CameraConfig = field(default_factory=CameraConfig)
    printer_camera: PrinterCameraConfig = field(default_factory=PrinterCameraConfig)
    tapo: TapoConfig = field(default_factory=TapoConfig)
    spotify: SpotifyConfig = field(default_factory=SpotifyConfig)
    waste: WasteConfig = field(default_factory=WasteConfig)
    calendar: CalendarConfig = field(default_factory=CalendarConfig)
    orbit: OrbitConfig = field(default_factory=OrbitConfig)
    weather: WeatherConfig = field(default_factory=WeatherConfig)
    traffic: TrafficConfig = field(default_factory=TrafficConfig)
    media: MediaConfig = field(default_factory=MediaConfig)
    internet: InternetConfig = field(default_factory=InternetConfig)
    lan: LanConfig = field(default_factory=LanConfig)
    display: DisplayConfig = field(default_factory=DisplayConfig)
    touch: TouchConfig = field(default_factory=TouchConfig)
    cache_path: str = str(DEFAULT_CACHE_PATH)


def _merge_dataclass(dc_obj: Any, raw: dict[str, Any] | None) -> None:
    if not isinstance(raw, dict):
        return
    for key, val in raw.items():
        if hasattr(dc_obj, key):
            setattr(dc_obj, key, val)


def valid_shows(shows):
    return (isinstance(shows, list) and len(shows) <= 20
            and all(isinstance(s, dict) and set(s)=={"id","name"}
                    and type(s["id"]) is int and 0 < s["id"] < 100000000
                    and isinstance(s["name"], str) and 0 < len(s["name"]) <= 100
                    and s["name"].isprintable() for s in shows)
            and len({s["id"] for s in shows}) == len(shows))


def valid_time(value):
    import re
    return isinstance(value, str) and bool(re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]",value))


# Previously shipped full menus, including older layouts expanded on upgrade.
_LEGACY_MENUS = (
    [2, 3, 8, 7, 0, 1, 5, 6, 15, 16, 17, 18, 4, 9, 10, 11, 12, 13, 14, 19, 20, 21, 24, 23, 22],
    [2, 3, 8, 7, 0, 1, 5, 6, 15, 16, 17, 18, 4, 9, 10, 11, 12, 13, 14, 19, 20, 21, 22, 23, 24],
    [19, 20, 21, 13, 3, 8, 7, 24, 15, 16, 4, 23, 2, 0, 1, 5, 6, 17, 9, 10, 11, 12, 14, 22, 18],
    [19, 20, 21, 13, 3, 8, 7, 18, 15, 16, 4, 23, 2, 0, 1, 5, 6, 17, 9, 10, 11, 12, 14, 22, 24],
    [19, 20, 21, 13, 3, 8, 7, 18, 15, 16, 17, 22, 2, 0, 1, 5, 6, 4, 9, 10, 11, 12, 14, 23, 24],
)


def _load_menu(display: DisplayConfig) -> None:
    from .constants import DEFAULT_ORDER, VIEW_COUNT, VIEW_HOME, VIEW_CLOCK, VIEW_BGG, VIEW_CHESS, VIEW_SOKOBAN, VIEW_TIMELAPSE, VIEW_PRINTER_CAM, VIEW_LAN, VIEW_TAPO, VIEW_COMICS, VIEW_TV, VIEW_PARKING, VIEW_HASHI, VIEW_NONOGRAM, favorite_views

    order, version = display.views, display.menu_version
    original_order=order[:] if isinstance(order,list) else []
    if not isinstance(order, list) or not order or not all(type(v) is int and v in range(VIEW_COUNT) for v in order):
        order = DEFAULT_ORDER
    elif version in (1, 2, 3, 4):
        # Only expand complete old menus. A shorter list can mean deliberately hidden apps.
        if version == 1 and sorted(order) == list(range(19)):
            order = order + [19, 20, 21, 24, 23, 22]
        if version <= 2 and sorted(order) == list(range(23)):
            order = order + [23]
        if version <= 3 and sorted(order) == list(range(24)):
            order = order + [24]
        if order in _LEGACY_MENUS:
            order = DEFAULT_ORDER
        elif VIEW_HOME in order and display.start_view != VIEW_CLOCK:
            order = [v for v in order if v != VIEW_CLOCK]
    # A full v5 menu gets the new app. Deliberately reduced menus stay reduced.
    if version in (1, 2, 3, 4, 5) and VIEW_BGG not in order and set(order) >= set(range(25)) - {VIEW_CLOCK}:
        order = order + [VIEW_BGG]
    if version in (1,2,3,4,5,6) and VIEW_CHESS not in order and set(order) >= set(range(26)) - {VIEW_CLOCK}:
        order=order+[VIEW_CHESS]
    if version in (1,2,3,4,5,6,7) and VIEW_SOKOBAN not in order and set(order) >= set(range(27)) - {VIEW_CLOCK}:
        order=order+[VIEW_SOKOBAN]
    if version in (1,2,3,4,5,6,7,8) and VIEW_TIMELAPSE not in order and set(order) >= set(range(28)) - {VIEW_CLOCK}:
        index=order.index(VIEW_PRINTER_CAM)+1
        order=order[:index]+[VIEW_TIMELAPSE]+order[index:]
    if version in range(1,10) and VIEW_LAN not in order and set(order) >= set(range(29)) - {VIEW_CLOCK}:
        index=order.index(VIEW_TAPO)+1
        order=order[:index]+[VIEW_LAN]+order[index:]
    if version in range(1,11) and VIEW_COMICS not in order and set(order) >= set(range(30)) - {VIEW_CLOCK}:
        order=order+[VIEW_COMICS]
    if version in range(1,12) and VIEW_TV not in order and set(order) >= set(range(31)) - {VIEW_CLOCK}:
        order=order+[VIEW_TV]
    if version in range(1,13) and set(order) >= set(range(32)) - {VIEW_CLOCK}:
        order=order+[v for v in (VIEW_PARKING,VIEW_HASHI,VIEW_NONOGRAM) if v not in order]
        # Regroup the historical default menu under Hry; preserve any custom order.
        old_default=[19,3,20,7,21,18,4,16,8,9,10,11,13,12,14,17,0,1,28,5,29,24,6,23,22,15,25,26,27,30,31]
        if original_order in ([v for v in old_default if v in original_order],
                              [v for v in DEFAULT_ORDER if v in original_order]) or original_order in _LEGACY_MENUS:
            order=DEFAULT_ORDER
    display.views = list(dict.fromkeys(order))
    display.favorites = favorite_views(display.views, display.favorites)
    if display.start_view not in display.views:
        display.start_view = display.views[0]


def load_config(path: str | Path | None = None) -> AppConfig:
    cfg = AppConfig()
    cfg_path = Path(path) if path else DEFAULT_CONFIG_PATH
    if cfg_path.exists():
        with cfg_path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        _merge_dataclass(cfg.boardgames, data.get("boardgames"))
        _merge_dataclass(cfg.updates, data.get("updates"))
        _merge_dataclass(cfg.admin, data.get("admin"))
        _merge_dataclass(cfg.location, data.get("location"))
        _merge_dataclass(cfg.camera, data.get("camera"))
        _merge_dataclass(cfg.printer_camera, data.get("printer_camera"))
        _merge_dataclass(cfg.tapo, data.get("tapo"))
        _merge_dataclass(cfg.spotify, data.get("spotify"))
        _merge_dataclass(cfg.waste, data.get("waste"))
        _merge_dataclass(cfg.calendar, data.get("calendar"))
        _merge_dataclass(cfg.orbit, data.get("orbit"))
        _merge_dataclass(cfg.weather, data.get("weather"))
        _merge_dataclass(cfg.traffic, data.get("traffic"))
        _merge_dataclass(cfg.media, data.get("media"))
        _merge_dataclass(cfg.internet, data.get("internet"))
        _merge_dataclass(cfg.lan, data.get("lan"))
        _merge_dataclass(cfg.display, data.get("display"))
        _merge_dataclass(cfg.touch, data.get("touch"))
        if "cache_path" in data:
            cfg.cache_path = str(data["cache_path"])

    if cfg.traffic.destination not in ("Bratislava","Rovinka","Šamorín"):
        cfg.traffic.destination = "Bratislava"
    if not valid_time(cfg.traffic.arrival):
        cfg.traffic.arrival = "09:00"
    if type(cfg.media.genre) is not int:
        cfg.media.genre = 0
    if not valid_shows(cfg.media.shows):
        cfg.media.shows = []
    from .services.boardgames import imports
    for name in ("bestsellers", "hotness"):
        try:
            imports(getattr(cfg.boardgames,name))
        except ValueError:
            setattr(cfg.boardgames,name,"")
    if not isinstance(cfg.boardgames.token, str) or not cfg.boardgames.token.isprintable():
        cfg.boardgames.token = ""
    for name in ("imported_at", "hotness_imported_at"):
        if type(getattr(cfg.boardgames,name)) not in (float,int):
            setattr(cfg.boardgames,name,0.)
    _load_menu(cfg.display)
    for obj, attr, low, high, default in (
        (cfg.traffic, "buffer", 0, 60, 5),
        (cfg.media, "min_rating", 0, 9, 7),
        (cfg.media, "interval_minutes", 10, 1440, 30),
        (cfg.weather, "interval_minutes", 5, 1440, 15),
        (cfg.internet, "upload_mib", 0, 16, 2),
        (cfg.internet, "size_mib", 1, 64, 16),
        (cfg.internet, "interval_minutes", 1, 1440, 10),
    ):
        value = getattr(obj, attr)
        if type(value) is not int or not low <= value <= high:
            setattr(obj, attr, default)
    # Clean empty strings from tapo plug_ips and calendar ical_urls
    cfg.tapo.plug_ips = [ip.strip() for ip in cfg.tapo.plug_ips if isinstance(ip, str) and ip.strip()]
    if isinstance(cfg.calendar.ical_urls, str):
        cfg.calendar.ical_urls = [cfg.calendar.ical_urls.strip()] if cfg.calendar.ical_urls.strip() else []
    else:
        cfg.calendar.ical_urls = [u.strip() for u in cfg.calendar.ical_urls if isinstance(u, str) and u.strip()]
    return cfg


def write_private(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".meteo-private-", delete=False) as f:
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


def merge(path, updates):
    raw = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    for key, value in updates.items():
        section, name = key.split(".")
        raw.setdefault(section, {})[name] = value
    write_private(path, json.dumps(raw, indent=2, ensure_ascii=False).encode() + b"\n")


class LocalCache:
    """Thread-safe JSON key-value store (persists camera IP, Tapo IPs, rotated Spotify refresh token)."""

    def __init__(self, path: str | Path = DEFAULT_CACHE_PATH):
        self.path = Path(path)
        self._data: dict[str, Any] = {}
        self._load()

    def _load(self) -> None:
        if self.path.exists():
            try:
                self._data = json.loads(self.path.read_text(encoding="utf-8"))
            except Exception:
                self._data = {}

    def get(self, key: str, default: Any = None) -> Any:
        return self._data.get(key, default)

    def set(self, key: str, value: Any) -> None:
        self._data[key] = value
        self._save()

    def delete(self, key: str) -> None:
        if key in self._data:
            del self._data[key]
            self._save()

    def _save(self) -> None:
        try:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)
        except Exception:
            pass
