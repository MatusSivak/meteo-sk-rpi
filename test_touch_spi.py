#!/usr/bin/env python3
"""Direct SPI diagnostic for XPT2046 on /dev/spidev0.1 (bypasses PENIRQ / GPIO 17).

Temporarily switches spi0.1 from ads7846 to spidev, reads raw Z1, Z2, X, Y
from the XPT2046 controller for 10 seconds while you press the screen,
and restores ads7846 on exit.
"""

from __future__ import annotations

import array
import fcntl
import os
import subprocess
import sys
import time
import struct

SPI_IOC_MESSAGE_1 = 0x40206B00
SPI_IOC_WR_MODE = 0x40016B01
SPI_IOC_WR_BITS_PER_WORD = 0x40016B03
SPI_IOC_WR_MAX_SPEED_HZ = 0x40046B04


def _write_sysfs(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _bind_spidev() -> bool:
    subprocess.run(["modprobe", "spidev"], check=False)
    if os.path.exists("/sys/bus/spi/drivers/ads7846/spi0.1"):
        _write_sysfs("/sys/bus/spi/drivers/ads7846/unbind", "spi0.1")
    if not os.path.exists("/dev/spidev0.1"):
        _write_sysfs("/sys/bus/spi/devices/spi0.1/driver_override", "spidev")
        _write_sysfs("/sys/bus/spi/drivers/spidev/bind", "spi0.1")
    for _ in range(20):
        if os.path.exists("/dev/spidev0.1"):
            return True
        time.sleep(0.05)
    return False


def _restore_ads7846() -> None:
    try:
        if os.path.exists("/sys/bus/spi/drivers/spidev/spi0.1"):
            _write_sysfs("/sys/bus/spi/drivers/spidev/unbind", "spi0.1")
        if os.path.exists("/sys/bus/spi/devices/spi0.1/driver_override"):
            _write_sysfs("/sys/bus/spi/devices/spi0.1/driver_override", "\n")
        if os.path.exists("/sys/bus/spi/drivers/ads7846/bind"):
            _write_sysfs("/sys/bus/spi/drivers/ads7846/bind", "spi0.1")
    except Exception:
        pass


def _xfer(fd: int, cmd: int, speed_hz: int = 500_000) -> int:
    tx = array.array("B", [cmd, 0x00, 0x00])
    rx = array.array("B", [0x00, 0x00, 0x00])
    tr = struct.pack(
        "=QQIIHBBBBBB",
        tx.buffer_info()[0],
        rx.buffer_info()[0],
        3,
        speed_hz,
        10,
        8,
        0,
        0,
        0,
        0,
        0,
    )
    fcntl.ioctl(fd, SPI_IOC_MESSAGE_1, tr)
    return (((rx[1] << 8) | rx[2]) >> 3) & 0x0FFF


def _pinctrl_17() -> str:
    try:
        out = subprocess.check_output(["pinctrl", "get", "17"], text=True, stderr=subprocess.DEVNULL)
        return out.strip()
    except Exception:
        return "?"


def main() -> int:
    if os.geteuid() != 0:
        print("Spusti cez sudo: sudo python3 test_touch_spi.py")
        return 1

    print("Prepinam spi0.1 na priame SPI citanie (bez GPIO 17 IRQ)...")
    if not _bind_spidev():
        print("CHYBA: Nepodarilo sa otvorit /dev/spidev0.1")
        return 1

    fd = -1
    try:
        fd = os.open("/dev/spidev0.1", os.O_RDWR)
        fcntl.ioctl(fd, SPI_IOC_WR_MODE, struct.pack("B", 0))
        fcntl.ioctl(fd, SPI_IOC_WR_BITS_PER_WORD, struct.pack("B", 8))
        fcntl.ioctl(fd, SPI_IOC_WR_MAX_SPEED_HZ, struct.pack("I", 500_000))

        # Dummy read with PD=00 to ensure PENIRQ is enabled
        _xfer(fd, 0x90)
        time.sleep(0.05)
        print(f"Po 500kHz SPI init -> {_pinctrl_17()}")
        print("Teraz 10 sekund ZATLAC NECHTOM na rozne miesta displeja (vlavo, vpravo, stred)...")
        print(f"{'t(s)':>5}  {'Z1':>5}  {'Z2':>5}  {'X':>5}  {'Y':>5}  {'GPIO17'}")
        t0 = time.monotonic()
        while time.monotonic() - t0 < 10.0:
            z1 = _xfer(fd, 0xB1)
            z2 = _xfer(fd, 0xC1)
            x = _xfer(fd, 0xD1)
            y = _xfer(fd, 0x90)  # PD=00 at end to re-enable PENIRQ
            g17 = "hi" if " hi " in f" {_pinctrl_17()} " else "lo"
            dt = time.monotonic() - t0
            mark = " <--- DOTYK!" if z1 > 80 and z2 < 4050 else ""
            print(f"{dt:5.1f}  {z1:5d}  {z2:5d}  {x:5d}  {y:5d}  {g17}{mark}", flush=True)
            time.sleep(0.35)
    finally:
        if fd >= 0:
            os.close(fd)
        _restore_ads7846()
        print("Hotovo (ads7846 obnoveny).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
