"""Configuration management and persistent local cache (replaces ESP32 NVS Preferences)."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.json"
DEFAULT_CACHE_PATH = Path(__file__).resolve().parent.parent / ".meteo_cache.json"
DEFAULT_CALIB_PATH = Path(__file__).resolve().parent.parent / "touch_calibration.json"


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


@dataclass
class MediaConfig:
    enabled: bool = True
    base_url: str = "https://piratebay.party"
    tmdb_key: str = ""
    interval_minutes: int = 30


@dataclass
class OrbitConfig:
    starlink_ids: list[int] = field(default_factory=lambda: [44714, 44718])


@dataclass
class WeatherConfig:
    interval_minutes: int = 15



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
    menu_version: int = 1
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
class AdminConfig:
    enabled: bool = False
    port: int = 8080


@dataclass
class AppConfig:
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
    display: DisplayConfig = field(default_factory=DisplayConfig)
    touch: TouchConfig = field(default_factory=TouchConfig)
    cache_path: str = str(DEFAULT_CACHE_PATH)


def _merge_dataclass(dc_obj: Any, raw: dict[str, Any] | None) -> None:
    if not isinstance(raw, dict):
        return
    for key, val in raw.items():
        if hasattr(dc_obj, key):
            setattr(dc_obj, key, val)


def load_config(path: str | Path | None = None) -> AppConfig:
    cfg = AppConfig()
    cfg_path = Path(path) if path else DEFAULT_CONFIG_PATH
    if cfg_path.exists():
        with cfg_path.open("r", encoding="utf-8") as f:
            data = json.load(f)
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
        _merge_dataclass(cfg.display, data.get("display"))
        _merge_dataclass(cfg.touch, data.get("touch"))
        if "cache_path" in data:
            cfg.cache_path = str(data["cache_path"])

    from .constants import DEFAULT_ORDER, VIEW_HOME, VIEW_CLOCK
    order = cfg.display.views
    if cfg.display.menu_version == 1:
        if order is None and cfg.display.start_view == VIEW_CLOCK:
            cfg.display.start_view = VIEW_HOME
        if isinstance(order, list) and len(order) == 19 and all(i in order for i in range(19)):
            order = order + [v for v in DEFAULT_ORDER if v >= VIEW_HOME]
    if not isinstance(order, list) or not order or not all(type(v) is int and v in DEFAULT_ORDER for v in order):
        order = DEFAULT_ORDER
    cfg.display.views = list(dict.fromkeys(order))
    if cfg.display.start_view not in cfg.display.views:
        cfg.display.start_view = cfg.display.views[0]
    for obj, attr, low, high, default in (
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
