"""XPT2046 / ADS7846 resistive touch input driver with calibration, filtering, and gesture recognition."""

from __future__ import annotations

import array
import fcntl
import json
import os
import queue
import select
import statistics
import struct
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from ..config import TouchConfig

try:
    import evdev  # type: ignore
    from evdev import ecodes  # type: ignore
except ImportError:
    evdev = None
    ecodes = None


# Linux input event constants (fallback if python-evdev is not installed)
EV_SYN = 0x00
EV_KEY = 0x01
EV_ABS = 0x03
BTN_TOUCH = 0x14A
ABS_X = 0x00
ABS_Y = 0x01
ABS_PRESSURE = 0x18

# Linux spidev ioctl constants (ABI-identical on 32-bit and 64-bit Linux)
SPI_IOC_MESSAGE_1 = 0x40206B00
SPI_IOC_WR_MODE = 0x40016B01
SPI_IOC_WR_BITS_PER_WORD = 0x40016B03
SPI_IOC_WR_MAX_SPEED_HZ = 0x40046B04
DEFAULT_SPI_TOUCH_DEV = "/dev/spidev0.1"


@dataclass
class TouchEvent:
    kind: str  # "down", "tap", "double_tap", "long_press", "swipe_left", "swipe_right", "swipe_up", "swipe_down", "key"
    x: int = 0
    y: int = 0
    key: str = ""
    ts: float = 0.0


@dataclass
class TouchCalibration:
    swap_xy: bool = True
    invert_x: bool = False
    invert_y: bool = True
    min_x: int = 200
    max_x: int = 3900
    min_y: int = 200
    max_y: int = 3900
    backend: str = "auto"  # "auto", "evdev", or "spidev"

    @classmethod
    def load(cls, cfg: TouchConfig) -> "TouchCalibration":
        cal = cls(
            swap_xy=cfg.swap_xy,
            invert_x=cfg.invert_x,
            invert_y=cfg.invert_y,
            min_x=cfg.min_x,
            max_x=cfg.max_x,
            min_y=cfg.min_y,
            max_y=cfg.max_y,
        )
        p = Path(cfg.calibration_file)
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                cal.swap_xy = bool(data.get("swap_xy", cal.swap_xy))
                cal.invert_x = bool(data.get("invert_x", cal.invert_x))
                cal.invert_y = bool(data.get("invert_y", cal.invert_y))
                cal.min_x = int(data.get("min_x", cal.min_x))
                cal.max_x = int(data.get("max_x", cal.max_x))
                cal.min_y = int(data.get("min_y", cal.min_y))
                cal.max_y = int(data.get("max_y", cal.max_y))
                if "backend" in data:
                    cal.backend = str(data["backend"])
            except Exception:
                pass
        return cal

    def save(self, path: str | Path) -> None:
        Path(path).write_text(
            json.dumps(
                {
                    "swap_xy": self.swap_xy,
                    "invert_x": self.invert_x,
                    "invert_y": self.invert_y,
                    "min_x": self.min_x,
                    "max_x": self.max_x,
                    "min_y": self.min_y,
                    "max_y": self.max_y,
                    "backend": self.backend,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    def map_point(self, raw_x: int, raw_y: int, width: int = 480, height: int = 320) -> tuple[int, int]:
        rx, ry = (raw_y, raw_x) if self.swap_xy else (raw_x, raw_y)
        span_x = max(1, self.max_x - self.min_x)
        span_y = max(1, self.max_y - self.min_y)
        nx = (rx - self.min_x) / span_x
        ny = (ry - self.min_y) / span_y
        if self.invert_x:
            nx = 1.0 - nx
        if self.invert_y:
            ny = 1.0 - ny
        sx = int(round(max(0.0, min(1.0, nx)) * (width - 1)))
        sy = int(round(max(0.0, min(1.0, ny)) * (height - 1)))
        return sx, sy


def _spi_bus_dev_name(spi_dev: str) -> str:
    base = os.path.basename(spi_dev)  # "spidev0.1"
    if base.startswith("spidev"):
        return f"spi{base[6:]}"  # "spi0.1"
    return "spi0.1"


def ensure_xpt2046_spidev(spi_dev: str = DEFAULT_SPI_TOUCH_DEV) -> bool:
    """Bind the XPT2046 SPI chip-select (e.g. spi0.1) to spidev so we can poll it without PENIRQ."""
    bus_dev = _spi_bus_dev_name(spi_dev)
    if os.path.exists(spi_dev):
        if os.geteuid() == 0:
            try:
                os.chmod(spi_dev, 0o666)
            except Exception:
                pass
        return os.access(spi_dev, os.R_OK | os.W_OK)

    if os.geteuid() != 0:
        return False

    try:
        subprocess.run(["modprobe", "spidev"], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        ads_bound = f"/sys/bus/spi/drivers/ads7846/{bus_dev}"
        if os.path.exists(ads_bound):
            Path("/sys/bus/spi/drivers/ads7846/unbind").write_text(bus_dev, encoding="utf-8")
        override = f"/sys/bus/spi/devices/{bus_dev}/driver_override"
        if os.path.exists(override):
            Path(override).write_text("spidev", encoding="utf-8")
        bind_path = "/sys/bus/spi/drivers/spidev/bind"
        if os.path.exists(bind_path) and not os.path.exists(f"/sys/bus/spi/drivers/spidev/{bus_dev}"):
            Path(bind_path).write_text(bus_dev, encoding="utf-8")
        for _ in range(30):
            if os.path.exists(spi_dev):
                try:
                    os.chmod(spi_dev, 0o666)
                except Exception:
                    pass
                return True
            time.sleep(0.05)
    except Exception as exc:
        print(f"[TOUCH] Failed to bind {bus_dev} to spidev: {exc}")
    return os.path.exists(spi_dev)


class Xpt2046SpiReader:
    """Direct SPI reader for XPT2046 touch controller (works even when GPIO 17 PENIRQ is stuck or dead)."""

    Z1_PRESS_MIN = 65
    Z1_CONFIRM_MIN = 50
    Z2_PRESS_MAX = 4030

    def __init__(self, spi_dev: str = DEFAULT_SPI_TOUCH_DEV, speed_hz: int = 500_000):
        self.spi_dev = spi_dev
        self.speed_hz = speed_hz
        self._fd: int = -1

    def open(self) -> None:
        if self._fd >= 0:
            return
        fd = os.open(self.spi_dev, os.O_RDWR)
        try:
            fcntl.ioctl(fd, SPI_IOC_WR_MODE, struct.pack("B", 0))
            fcntl.ioctl(fd, SPI_IOC_WR_BITS_PER_WORD, struct.pack("B", 8))
            fcntl.ioctl(fd, SPI_IOC_WR_MAX_SPEED_HZ, struct.pack("I", self.speed_hz))
        except Exception:
            os.close(fd)
            raise
        self._fd = fd
        # Warm-up dummy read to wake ADC & leave PENIRQ enabled
        try:
            self._xfer(0x90)
        except Exception:
            pass

    def close(self) -> None:
        if self._fd >= 0:
            try:
                os.close(self._fd)
            except Exception:
                pass
            self._fd = -1

    def _xfer(self, cmd: int) -> int:
        tx = array.array("B", [cmd, 0x00, 0x00])
        rx = array.array("B", [0x00, 0x00, 0x00])
        tr = struct.pack(
            "=QQIIHBBBBBB",
            tx.buffer_info()[0],
            rx.buffer_info()[0],
            3,
            self.speed_hz,
            8,
            8,
            0,
            0,
            0,
            0,
            0,
        )
        fcntl.ioctl(self._fd, SPI_IOC_MESSAGE_1, tr)
        return (((rx[1] << 8) | rx[2]) >> 3) & 0x0FFF

    def read_sample(self) -> tuple[int, int, int] | None:
        """Return (raw_x, raw_y, z1) if screen is pressed, else None."""
        if self._fd < 0:
            return None
        z1 = self._xfer(0xB1)
        if z1 < self.Z1_PRESS_MIN:
            return None
        z2 = self._xfer(0xC1)
        if z2 > self.Z2_PRESS_MAX:
            return None

        # 3-sample median removes resistive settling noise
        xs = [self._xfer(0xD1), self._xfer(0xD1), self._xfer(0xD1)]
        ys = [self._xfer(0x91), self._xfer(0x91), self._xfer(0x91)]
        # Re-verify pressure after X/Y read (eliminates lift-off coordinate spikes)
        z1_after = self._xfer(0xB0)
        if z1_after < self.Z1_CONFIRM_MIN:
            return None

        xs.sort()
        ys.sort()
        rx, ry = xs[1], ys[1]
        if rx <= 15 or rx >= 4085 or ry <= 15 or ry >= 4085:
            return None
        return rx, ry, (z1 + z1_after) // 2


def find_xpt2046_device(preferred: str = "auto") -> str | None:
    if preferred and preferred != "auto":
        return preferred if os.path.exists(preferred) else None

    # 1. Try evdev discovery first
    if evdev is not None:
        try:
            devices = [evdev.InputDevice(p) for p in evdev.list_devices()]
            # Priority 1: explicit ADS7846 / XPT2046 / touchscreen name
            for dev in devices:
                lname = (dev.name or "").lower()
                if any(k in lname for k in ("ads7846", "xpt2046", "touchscreen", "tsc2007", "goodix", "ft5406")):
                    return dev.path
            # Priority 2: any device advertising ABS_X, ABS_Y and BTN_TOUCH
            for dev in devices:
                caps = dev.capabilities()
                abs_codes = [c[0] if isinstance(c, tuple) else c for c in caps.get(ecodes.EV_ABS, [])]
                key_codes = caps.get(ecodes.EV_KEY, [])
                if ecodes.ABS_X in abs_codes and ecodes.ABS_Y in abs_codes and ecodes.BTN_TOUCH in key_codes:
                    return dev.path
        except Exception:
            pass

    # 2. Sysfs fallback (works without python-evdev)
    sys_input = Path("/sys/class/input")
    if sys_input.exists():
        for ev_dir in sorted(sys_input.glob("event*")):
            name_file = ev_dir / "device" / "name"
            if name_file.exists():
                try:
                    name = name_file.read_text(encoding="utf-8", errors="ignore").strip().lower()
                    if any(k in name for k in ("ads7846", "xpt2046", "touchscreen", "touch")):
                        dev_path = f"/dev/input/{ev_dir.name}"
                        if os.path.exists(dev_path):
                            return dev_path
                except Exception:
                    pass
    return None


class GestureRecognizer:
    """Converts raw press/move/release touch stream into clean tap, double-tap, long-press, and 4-way swipes."""

    SWIPE_MIN_PX = 48
    LONG_PRESS_SEC = 0.65
    DOUBLE_TAP_SEC = 0.32
    DOUBLE_TAP_DIST = 48

    def __init__(self, emit_cb):
        self._emit = emit_cb
        self._pressed = False
        self._press_ts = 0.0
        self._start_x = 0
        self._start_y = 0
        self._cur_x = 0
        self._cur_y = 0
        self._xs: list[int] = []
        self._ys: list[int] = []
        self._last_tap_ts = 0.0
        self._last_tap_x = 0
        self._last_tap_y = 0

    def on_press(self, x: int, y: int, ts: float | None = None) -> None:
        now = ts if ts is not None else time.monotonic()
        if not self._pressed:
            self._pressed = True
            self._press_ts = now
            self._start_x = self._cur_x = x
            self._start_y = self._cur_y = y
            self._xs = [x]
            self._ys = [y]
            self._emit(TouchEvent("down", x, y, ts=now))
        else:
            self.on_move(x, y)

    def on_move(self, x: int, y: int) -> None:
        if not self._pressed:
            return
        self._xs.append(x)
        self._ys.append(y)
        # Keep short window for resistive touch smoothing
        if len(self._xs) == 3:
            # Refine start point using median of first 3 samples (removes XPT2046 landing spike)
            self._start_x = int(statistics.median(self._xs))
            self._start_y = int(statistics.median(self._ys))
        win_x = self._xs[-5:]
        win_y = self._ys[-5:]
        self._cur_x = int(statistics.median(win_x))
        self._cur_y = int(statistics.median(win_y))

    def on_release(self, ts: float | None = None) -> None:
        if not self._pressed:
            return
        now = ts if ts is not None else time.monotonic()
        self._pressed = False
        dur = now - self._press_ts
        dx = self._cur_x - self._start_x
        dy = self._cur_y - self._start_y

        if abs(dx) >= self.SWIPE_MIN_PX or abs(dy) >= self.SWIPE_MIN_PX:
            if abs(dx) >= abs(dy):
                kind = "swipe_left" if dx < 0 else "swipe_right"
            else:
                kind = "swipe_down" if dy > 0 else "swipe_up"
            self._emit(TouchEvent(kind, self._cur_x, self._cur_y, ts=now))
            return

        if dur >= self.LONG_PRESS_SEC:
            self._emit(TouchEvent("long_press", self._start_x, self._start_y, ts=now))
            return

        # Tap / Double-tap
        tap_x, tap_y = self._cur_x, self._cur_y
        if (
            self._last_tap_ts > 0
            and (now - self._last_tap_ts) <= self.DOUBLE_TAP_SEC
            and abs(tap_x - self._last_tap_x) <= self.DOUBLE_TAP_DIST
            and abs(tap_y - self._last_tap_y) <= self.DOUBLE_TAP_DIST
        ):
            self._last_tap_ts = 0.0
            self._emit(TouchEvent("double_tap", tap_x, tap_y, ts=now))
        else:
            self._last_tap_ts = now
            self._last_tap_x = tap_x
            self._last_tap_y = tap_y
            self._emit(TouchEvent("tap", tap_x, tap_y, ts=now))


class TouchManager:
    """Unified touch & keyboard input manager for XPT2046 (direct SPI or evdev) + optional Pygame mouse/keys."""

    def __init__(self, cfg: TouchConfig, width: int = 480, height: int = 320, use_pygame: bool = False):
        self.cfg = cfg
        self.width = width
        self.height = height
        self.use_pygame = use_pygame
        self.cal = TouchCalibration.load(cfg)
        self.events: queue.Queue[TouchEvent] = queue.Queue(maxsize=64)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._recognizer = GestureRecognizer(self._enqueue)
        self._pg_recognizer = GestureRecognizer(self._enqueue)

        self.spi_device: str | None = None
        self.device_path: str | None = None
        pref = (cfg.device or "auto").strip()
        if pref.startswith("/dev/spidev"):
            self.spi_device = pref
        elif pref == "spidev" or self.cal.backend == "spidev":
            self.spi_device = DEFAULT_SPI_TOUCH_DEV
        elif pref == "auto" and os.path.exists(DEFAULT_SPI_TOUCH_DEV) and os.access(DEFAULT_SPI_TOUCH_DEV, os.R_OK | os.W_OK):
            self.spi_device = DEFAULT_SPI_TOUCH_DEV

        if self.spi_device:
            ensure_xpt2046_spidev(self.spi_device)
        if not self.spi_device or not os.path.exists(self.spi_device):
            self.device_path = find_xpt2046_device(pref if not pref.startswith("/dev/spidev") and pref != "spidev" else "auto")

    def _enqueue(self, evt: TouchEvent) -> None:
        try:
            self.events.put_nowait(evt)
        except queue.Full:
            pass

    def start(self) -> None:
        if self.use_pygame:
            return
        if self.spi_device and os.path.exists(self.spi_device):
            self._thread = threading.Thread(target=self._spidev_loop, name="xpt2046-spi-touch", daemon=True)
            self._thread.start()
            print(f"[TOUCH] Direct SPI polling XPT2046 on {self.spi_device} (swap_xy={self.cal.swap_xy})")
        elif self.device_path:
            self._thread = threading.Thread(target=self._evdev_loop, name="xpt2046-touch", daemon=True)
            self._thread.start()
            print(f"[TOUCH] Listening on XPT2046 device {self.device_path} (swap_xy={self.cal.swap_xy})")
        else:
            if self.spi_device:
                print(
                    f"[TOUCH] Direct SPI touch configured ({self.spi_device}), but device is not bound yet. "
                    "Run: sudo python3 -m meteo_sk.hardware.touch --bind-spi"
                )
            else:
                print("[TOUCH] No XPT2046 /dev/spidev0.1 or /dev/input/event* device found.")

    def stop(self) -> None:
        self._stop.set()

    def poll_pygame(self) -> bool:
        """Pump Pygame mouse & keyboard events; returns False if window was closed."""
        if not self.use_pygame:
            return True
        import pygame  # type: ignore

        for ev in pygame.event.get():
            if ev.type == pygame.QUIT:
                return False
            if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1:
                self._pg_recognizer.on_press(ev.pos[0], ev.pos[1])
            elif ev.type == pygame.MOUSEMOTION and ev.buttons[0]:
                self._pg_recognizer.on_move(ev.pos[0], ev.pos[1])
            elif ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
                self._pg_recognizer.on_release()
            elif ev.type == pygame.KEYDOWN:
                if ev.key in (pygame.K_ESCAPE, pygame.K_q):
                    return False
                key_map = {
                    pygame.K_RIGHT: "next",
                    pygame.K_d: "next",
                    pygame.K_SPACE: "next",
                    pygame.K_LEFT: "prev",
                    pygame.K_a: "prev",
                    pygame.K_m: "menu",
                    pygame.K_p: "long",
                    pygame.K_r: "refresh",
                    pygame.K_c: "autocycle",
                    pygame.K_UP: "up",
                    pygame.K_DOWN: "down",
                }
                if ev.key in key_map:
                    self._enqueue(TouchEvent("key", key=key_map[ev.key], ts=time.monotonic()))
        return True

    def drain_events(self) -> list[TouchEvent]:
        out: list[TouchEvent] = []
        while True:
            try:
                out.append(self.events.get_nowait())
            except queue.Empty:
                break
        return out

    def _evdev_loop(self) -> None:
        assert self.device_path is not None
        if evdev is not None:
            self._evdev_loop_lib()
        else:
            self._evdev_loop_raw()

    def _evdev_loop_lib(self) -> None:
        """Primary XPT2046/ADS7846 reader using python-evdev (ABI-safe on 32-bit, time64, and 64-bit RPi OS)."""
        assert self.device_path is not None and evdev is not None and ecodes is not None
        debug = os.environ.get("METEO_DEBUG_TOUCH", "") == "1"

        while not self._stop.is_set():
            try:
                dev = evdev.InputDevice(self.device_path)
            except Exception as exc:
                print(f"[TOUCH] Cannot open {self.device_path}: {exc} (check 'input' group membership)")
                time.sleep(2.0)
                continue

            try:
                # Seed initial coordinates from kernel absinfo so repeated taps at identical X/Y always register
                raw_x = 0
                raw_y = 0
                has_x = False
                has_y = False
                try:
                    ax = dev.absinfo(ecodes.ABS_X)
                    ay = dev.absinfo(ecodes.ABS_Y)
                    if ax is not None:
                        raw_x, has_x = ax.value, True
                    if ay is not None:
                        raw_y, has_y = ay.value, True
                except Exception:
                    pass

                touching = False
                saw_btn_touch = False
                pressure = 1

                while not self._stop.is_set():
                    rlist, _, _ = select.select([dev.fd], [], [], 0.25)
                    if not rlist:
                        continue
                    for ev in dev.read():
                        if ev.type == ecodes.EV_ABS:
                            if ev.code in (ecodes.ABS_X, getattr(ecodes, "ABS_MT_POSITION_X", 0x35)):
                                raw_x = ev.value
                                has_x = True
                            elif ev.code in (ecodes.ABS_Y, getattr(ecodes, "ABS_MT_POSITION_Y", 0x36)):
                                raw_y = ev.value
                                has_y = True
                            elif ev.code == ecodes.ABS_PRESSURE:
                                pressure = ev.value
                                if not saw_btn_touch:
                                    if pressure > 0:
                                        touching = True
                                    elif touching:
                                        touching = False
                                        self._recognizer.on_release()
                        elif ev.type == ecodes.EV_KEY and ev.code == ecodes.BTN_TOUCH:
                            saw_btn_touch = True
                            if ev.value == 1:
                                touching = True
                            else:
                                touching = False
                                self._recognizer.on_release()
                        elif ev.type == ecodes.EV_SYN and ev.code == ecodes.SYN_REPORT:
                            if touching and has_x and has_y:
                                sx, sy = self.cal.map_point(raw_x, raw_y, self.width, self.height)
                                if debug:
                                    print(f"[TOUCH] raw=({raw_x},{raw_y}) p={pressure} -> ({sx},{sy})")
                                self._recognizer.on_press(sx, sy)
            except Exception as exc:
                print(f"[TOUCH] Read error on {self.device_path}: {exc}")
                time.sleep(1.0)
            finally:
                try:
                    dev.close()
                except Exception:
                    pass

    def _evdev_loop_raw(self) -> None:
        """Fallback raw /dev/input/eventX reader when python-evdev is unavailable."""
        assert self.device_path is not None
        is_64 = struct.calcsize("P") == 8
        fmt = "llHHi" if is_64 else "iiHHi"
        ev_size = struct.calcsize(fmt)

        raw_x = 0
        raw_y = 0
        has_x = False
        has_y = False
        touching = False

        while not self._stop.is_set():
            try:
                fd = os.open(self.device_path, os.O_RDONLY | os.O_NONBLOCK)
            except Exception as exc:
                print(f"[TOUCH] Cannot open {self.device_path}: {exc}")
                time.sleep(2.0)
                continue

            try:
                while not self._stop.is_set():
                    rlist, _, _ = select.select([fd], [], [], 0.25)
                    if not rlist:
                        continue
                    data = os.read(fd, ev_size * 32)
                    if not data:
                        break
                    for off in range(0, len(data) - (len(data) % ev_size), ev_size):
                        _sec, _usec, etype, code, val = struct.unpack_from(fmt, data, off)
                        if etype == EV_ABS:
                            if code in (ABS_X, 0x35):
                                raw_x = val
                                has_x = True
                            elif code in (ABS_Y, 0x36):
                                raw_y = val
                                has_y = True
                        elif etype == EV_KEY and code == BTN_TOUCH:
                            if val == 1:
                                touching = True
                            else:
                                touching = False
                                self._recognizer.on_release()
                        elif etype == EV_SYN and code == 0:
                            if touching and has_x and has_y:
                                sx, sy = self.cal.map_point(raw_x, raw_y, self.width, self.height)
                                self._recognizer.on_press(sx, sy)
            except Exception as exc:
                print(f"[TOUCH] Read error: {exc}")
                time.sleep(1.0)
            finally:
                try:
                    os.close(fd)
                except Exception:
                    pass

    def _spidev_loop(self) -> None:
        """Direct XPT2046 SPI polling loop (works even when GPIO 17 PENIRQ is stuck or broken)."""
        assert self.spi_device is not None
        debug = os.environ.get("METEO_DEBUG_TOUCH", "") == "1"

        while not self._stop.is_set():
            reader = Xpt2046SpiReader(self.spi_device)
            try:
                reader.open()
            except Exception as exc:
                print(f"[TOUCH] Cannot open {self.spi_device}: {exc}")
                time.sleep(2.0)
                continue

            touching = False
            miss_count = 0
            try:
                while not self._stop.is_set():
                    sample = reader.read_sample()
                    if sample is not None:
                        rx, ry, z1 = sample
                        miss_count = 0
                        touching = True
                        sx, sy = self.cal.map_point(rx, ry, self.width, self.height)
                        if debug:
                            print(f"[TOUCH-SPI] raw=({rx},{ry}) z1={z1} -> ({sx},{sy})")
                        self._recognizer.on_press(sx, sy)
                        time.sleep(0.018)
                    else:
                        if touching:
                            miss_count += 1
                            if miss_count >= 2:
                                touching = False
                                miss_count = 0
                                self._recognizer.on_release()
                            time.sleep(0.018)
                        else:
                            time.sleep(0.025)
            except Exception as exc:
                print(f"[TOUCH] SPI read error on {self.spi_device}: {exc}")
                time.sleep(1.0)
            finally:
                reader.close()


def _cli_main(argv: list[str]) -> int:
    if "--bind-spi" in argv:
        ok = ensure_xpt2046_spidev(DEFAULT_SPI_TOUCH_DEV)
        print(f"[TOUCH] bind {DEFAULT_SPI_TOUCH_DEV}: {'OK' if ok else 'FAILED'}")
        return 0 if ok else 1

    if "--bind-spi-if-configured" in argv:
        idx = argv.index("--bind-spi-if-configured")
        cal_path = Path(argv[idx + 1]) if idx + 1 < len(argv) else Path("touch_calibration.json")
        want_spi = False
        if cal_path.exists():
            try:
                data = json.loads(cal_path.read_text(encoding="utf-8"))
                want_spi = str(data.get("backend", "")) == "spidev"
            except Exception:
                pass
        if want_spi:
            ensure_xpt2046_spidev(DEFAULT_SPI_TOUCH_DEV)
        return 0

    return 0


if __name__ == "__main__":
    sys.exit(_cli_main(sys.argv[1:]))

