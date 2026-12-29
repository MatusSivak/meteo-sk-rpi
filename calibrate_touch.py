#!/usr/bin/env python3
"""Interactive 4-corner XPT2046 resistive touch calibration tool for Raspberry Pi 3.5" 480x320 TFT."""

from __future__ import annotations

import os
import select
import statistics
import struct
import sys
import time

from PIL import Image, ImageDraw

from meteo_sk.config import load_config
from meteo_sk.constants import COL_BG, COL_CYAN, COL_HILITE, COL_MUTED, COL_TXT, SCREEN_H, SCREEN_W
from meteo_sk.hardware.display import create_display
from meteo_sk.hardware.touch import (
    ABS_PRESSURE,
    ABS_X,
    ABS_Y,
    BTN_TOUCH,
    DEFAULT_SPI_TOUCH_DEV,
    EV_ABS,
    EV_KEY,
    EV_SYN,
    TouchCalibration,
    Xpt2046SpiReader,
    ensure_xpt2046_spidev,
    find_xpt2046_device,
)
from meteo_sk.ui.theme import draw_text


def _read_single_touch_spi(spi_path: str) -> tuple[int, int]:
    reader = Xpt2046SpiReader(spi_path)
    reader.open()
    xs: list[int] = []
    ys: list[int] = []
    touching = False
    miss_count = 0
    try:
        # Ensure panel is released before waiting for the new tap
        idle_ok = 0
        while idle_ok < 3:
            if reader.read_sample() is None:
                idle_ok += 1
            else:
                idle_ok = 0
            time.sleep(0.02)

        while True:
            sample = reader.read_sample()
            if sample is not None:
                rx, ry, _z1 = sample
                touching = True
                miss_count = 0
                xs.append(rx)
                ys.append(ry)
                time.sleep(0.018)
            else:
                if touching:
                    miss_count += 1
                    if miss_count >= 3:
                        touching = False
                        miss_count = 0
                        if xs:
                            sl = xs[1:] if len(xs) >= 3 else xs
                            sy = ys[1:] if len(ys) >= 3 else ys
                            return int(statistics.median(sl)), int(statistics.median(sy))
                    time.sleep(0.018)
                else:
                    time.sleep(0.025)
    finally:
        reader.close()


def _read_single_touch_raw(dev_path: str) -> tuple[int, int]:
    try:
        import evdev  # type: ignore
        from evdev import ecodes  # type: ignore
    except ImportError:
        evdev = None
        ecodes = None

    if evdev is not None and ecodes is not None:
        dev = evdev.InputDevice(dev_path)
        xs: list[int] = []
        ys: list[int] = []
        rx = ry = 0
        has_x = has_y = False
        try:
            ax = dev.absinfo(ecodes.ABS_X)
            ay = dev.absinfo(ecodes.ABS_Y)
            if ax is not None:
                rx, has_x = ax.value, True
            if ay is not None:
                ry, has_y = ay.value, True
        except Exception:
            pass
        touching = False
        try:
            for ev in dev.read_loop():
                if ev.type == ecodes.EV_ABS:
                    if ev.code in (ecodes.ABS_X, getattr(ecodes, "ABS_MT_POSITION_X", 0x35)):
                        rx, has_x = ev.value, True
                    elif ev.code in (ecodes.ABS_Y, getattr(ecodes, "ABS_MT_POSITION_Y", 0x36)):
                        ry, has_y = ev.value, True
                elif ev.type == ecodes.EV_KEY and ev.code == ecodes.BTN_TOUCH:
                    if ev.value == 1:
                        touching = True
                        xs.clear()
                        ys.clear()
                    elif ev.value == 0 and touching:
                        touching = False
                        if xs:
                            sl = xs[1:] if len(xs) >= 3 else xs
                            sy = ys[1:] if len(ys) >= 3 else ys
                            return int(statistics.median(sl)), int(statistics.median(sy))
                elif ev.type == ecodes.EV_SYN and ev.code == ecodes.SYN_REPORT and touching and has_x and has_y:
                    xs.append(rx)
                    ys.append(ry)
        finally:
            dev.close()

    is_64 = struct.calcsize("P") == 8
    fmt = "llHHi" if is_64 else "iiHHi"
    ev_size = struct.calcsize(fmt)
    fd = os.open(dev_path, os.O_RDONLY | os.O_NONBLOCK)
    xs = []
    ys = []
    rx = ry = 0
    has_x = has_y = False
    touching = False
    try:
        while True:
            rlist, _, _ = select.select([fd], [], [], 0.2)
            if not rlist:
                continue
            data = os.read(fd, ev_size * 32)
            for off in range(0, len(data) - (len(data) % ev_size), ev_size):
                _s, _u, etype, code, val = struct.unpack_from(fmt, data, off)
                if etype == EV_ABS:
                    if code in (ABS_X, 0x35):
                        rx, has_x = val, True
                    elif code in (ABS_Y, 0x36):
                        ry, has_y = val, True
                elif etype == EV_KEY and code == BTN_TOUCH:
                    if val == 1:
                        touching = True
                        xs.clear()
                        ys.clear()
                    elif val == 0 and touching:
                        touching = False
                        if xs:
                            sl = xs[1:] if len(xs) >= 3 else xs
                            sy = ys[1:] if len(ys) >= 3 else ys
                            return int(statistics.median(sl)), int(statistics.median(sy))
                elif etype == EV_SYN and code == 0 and touching and has_x and has_y:
                    xs.append(rx)
                    ys.append(ry)
    finally:
        os.close(fd)


def _fix_file_owner(path: str) -> None:
    """When run with sudo, keep touch_calibration.json owned by the regular user."""
    if os.geteuid() != 0:
        return
    uid_s = os.environ.get("SUDO_UID")
    gid_s = os.environ.get("SUDO_GID")
    if uid_s and gid_s:
        try:
            os.chown(path, int(uid_s), int(gid_s))
        except Exception:
            pass


def main() -> int:
    cfg = load_config()
    existing_cal = TouchCalibration.load(cfg.touch)
    use_spi = (
        "--spi" in sys.argv
        or cfg.touch.device == "spidev"
        or cfg.touch.device.startswith("/dev/spidev")
        or existing_cal.backend == "spidev"
        or os.path.exists(DEFAULT_SPI_TOUCH_DEV)
    )

    spi_dev = cfg.touch.device if cfg.touch.device.startswith("/dev/spidev") else DEFAULT_SPI_TOUCH_DEV
    dev: str | None = None

    if use_spi:
        if not ensure_xpt2046_spidev(spi_dev):
            print(f"ERROR: Could not bind or open {spi_dev}.")
            print("Run with sudo once: sudo python3 calibrate_touch.py --spi")
            return 1
        print(f"Using direct SPI XPT2046 touch: {spi_dev}")
    else:
        dev = find_xpt2046_device(cfg.touch.device)
        if not dev:
            print("ERROR: XPT2046 / ADS7846 touch device not found in /dev/input/event*.")
            print("Tip: If your board's GPIO 17 PENIRQ is stuck low, run: sudo python3 calibrate_touch.py --spi")
            return 1
        print(f"Using touch device: {dev}")

    display = create_display(cfg.display)

    margin = 40
    targets = [
        ("HORNÝ ĽAVÝ", margin, margin),
        ("HORNÝ PRAVÝ", SCREEN_W - margin, margin),
        ("DOLNÝ PRAVÝ", SCREEN_W - margin, SCREEN_H - margin),
        ("DOLNÝ ĽAVÝ", margin, SCREEN_H - margin),
    ]
    samples: list[tuple[int, int]] = []

    try:
        for idx, (label, tx, ty) in enumerate(targets, start=1):
            img = Image.new("RGB", (SCREEN_W, SCREEN_H), COL_BG)
            d = ImageDraw.Draw(img)
            draw_text(d, (240, 118), f"Kalibrácia dotyku ({idx}/4)", size=18, color=COL_CYAN, weight="semibold", anchor="mm")
            draw_text(d, (240, 150), f"Ťukni na krížik: {label}", size=15, color=COL_TXT, weight="medium", anchor="mm")
            mode_txt = "Priame SPI (XPT2046)" if use_spi else "evdev (ADS7846)"
            draw_text(d, (240, 180), f"Zatlač nechtom alebo stylusom • {mode_txt}", size=11, color=COL_MUTED, anchor="mm")
            d.ellipse((tx - 16, ty - 16, tx + 16, ty + 16), outline=COL_HILITE, width=2)
            d.line((tx - 24, ty, tx + 24, ty), fill=COL_HILITE, width=2)
            d.line((tx, ty - 24, tx, ty + 24), fill=COL_HILITE, width=2)
            display.present(img)

            if use_spi:
                rx, ry = _read_single_touch_spi(spi_dev)
            else:
                assert dev is not None
                rx, ry = _read_single_touch_raw(dev)
            print(f"  Corner {idx} ({label}): raw=({rx}, {ry})", flush=True)
            samples.append((rx, ry))
            time.sleep(0.30)

        tl, tr, br, bl = samples
        # Determine whether screen X axis maps to raw X or raw Y
        dx_raw_x = abs((tr[0] + br[0]) - (tl[0] + bl[0]))
        dx_raw_y = abs((tr[1] + br[1]) - (tl[1] + bl[1]))
        swap_xy = dx_raw_y > dx_raw_x

        def axis_x(pt: tuple[int, int]) -> int:
            return pt[1] if swap_xy else pt[0]

        def axis_y(pt: tuple[int, int]) -> int:
            return pt[0] if swap_xy else pt[1]

        left_x = (axis_x(tl) + axis_x(bl)) / 2.0
        right_x = (axis_x(tr) + axis_x(br)) / 2.0
        top_y = (axis_y(tl) + axis_y(tr)) / 2.0
        bot_y = (axis_y(bl) + axis_y(br)) / 2.0

        invert_x = right_x < left_x
        invert_y = bot_y < top_y

        # Extrapolate from margin=40 px out to screen edges (0..479, 0..319)
        frac_x = (SCREEN_W - 2 * margin) / float(SCREEN_W - 1)
        frac_y = (SCREEN_H - 2 * margin) / float(SCREEN_H - 1)
        span_x = abs(right_x - left_x) / frac_x
        span_y = abs(bot_y - top_y) / frac_y
        mid_x = (left_x + right_x) / 2.0
        mid_y = (top_y + bot_y) / 2.0

        cal = TouchCalibration(
            swap_xy=swap_xy,
            invert_x=invert_x,
            invert_y=invert_y,
            min_x=int(round(mid_x - span_x / 2.0)),
            max_x=int(round(mid_x + span_x / 2.0)),
            min_y=int(round(mid_y - span_y / 2.0)),
            max_y=int(round(mid_y + span_y / 2.0)),
            backend="spidev" if use_spi else "evdev",
        )
        cal.save(cfg.touch.calibration_file)
        _fix_file_owner(cfg.touch.calibration_file)
        print(f"Saved calibration to {cfg.touch.calibration_file}: {cal}")

        img = Image.new("RGB", (SCREEN_W, SCREEN_H), COL_BG)
        d = ImageDraw.Draw(img)
        draw_text(d, (240, 140), "Kalibrácia uložená!", size=22, color=COL_HILITE, weight="semibold", anchor="mm")
        draw_text(d, (240, 176), f"{cal.backend} • swap={swap_xy} inv=({invert_x},{invert_y})", size=12, color=COL_TXT, anchor="mm")
        display.present(img)
        time.sleep(1.5)
    finally:
        display.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())

