"""Display backends for Raspberry Pi 3.5" 480x320 TFT (/dev/fb1, /dev/fb0, Pygame, Headless)."""

from __future__ import annotations

import array
import fcntl
import mmap
import os
import struct
from pathlib import Path
from typing import Protocol

from PIL import Image

from ..config import DisplayConfig

try:
    import numpy as np  # type: ignore
except ImportError:
    np = None


# Linux framebuffer ioctl constants
FBIOGET_VSCREENINFO = 0x4600
FBIOGET_FSCREENINFO = 0x4602


class DisplayBackend(Protocol):
    width: int
    height: int

    def present(self, img: Image.Image, brightness_pct: int = 100) -> None: ...
    def set_backlight(self, brightness_pct: int) -> bool: ...
    def close(self) -> None: ...


class BacklightController:
    """Controls hardware backlight via sysfs or optional RPi GPIO PWM if available."""

    def __init__(self, gpio_pin: int = -1):
        self._sysfs_brightness: Path | None = None
        self._sysfs_max: int = 255
        self._pwm = None
        self._gpio = None
        self.has_hardware = False

        # 1. Check Linux sysfs backlight (e.g., /sys/class/backlight/fb_ili9486 or rpi_backlight)
        bl_root = Path("/sys/class/backlight")
        if bl_root.exists():
            for dev in sorted(bl_root.iterdir()):
                br = dev / "brightness"
                mx = dev / "max_brightness"
                if br.exists() and mx.exists() and os.access(br, os.W_OK):
                    try:
                        self._sysfs_max = max(1, int(mx.read_text().strip()))
                        self._sysfs_brightness = br
                        self.has_hardware = True
                        break
                    except Exception:
                        pass

        # 2. Optional GPIO PWM backlight (e.g. BCM 18 on Waveshare 3.5" Rev C / Piscreen)
        if not self.has_hardware and gpio_pin >= 0:
            try:
                import RPi.GPIO as GPIO  # type: ignore
                GPIO.setwarnings(False)
                GPIO.setmode(GPIO.BCM)
                GPIO.setup(gpio_pin, GPIO.OUT)
                self._pwm = GPIO.PWM(gpio_pin, 1000)
                self._pwm.start(100)
                self._gpio = GPIO
                self.has_hardware = True
            except Exception:
                self._pwm = None

    def set_brightness(self, pct: int) -> bool:
        pct = max(0, min(100, int(pct)))
        if self._sysfs_brightness is not None:
            try:
                val = int(round(self._sysfs_max * pct / 100.0))
                self._sysfs_brightness.write_text(f"{val}\n")
                return True
            except Exception:
                return False
        if self._pwm is not None:
            try:
                self._pwm.ChangeDutyCycle(pct)
                return True
            except Exception:
                return False
        return False

    def close(self) -> None:
        if self._pwm is not None:
            try:
                self._pwm.ChangeDutyCycle(100)
                self._pwm.stop()
            except Exception:
                pass
            self._pwm = None


def _apply_software_dim(img: Image.Image, brightness_pct: int) -> Image.Image:
    if brightness_pct >= 99:
        return img
    scale = max(0.05, min(1.0, brightness_pct / 100.0))
    lut = [int(i * scale) for i in range(256)] * 3
    return img.point(lut)


def _rgb_to_rgb565_bytes(img: Image.Image) -> bytes:
    if np is not None:
        arr = np.asarray(img, dtype=np.uint16)
        rgb565 = ((arr[:, :, 0] & 0xF8) << 8) | ((arr[:, :, 1] & 0xFC) << 3) | (arr[:, :, 2] >> 3)
        return rgb565.astype("<u2", copy=False).tobytes()
    # Pure-Python fallback (slower, only used if numpy isn't installed)
    raw = img.tobytes()
    out = array.array("H")
    out.fromlist([
        ((raw[i] & 0xF8) << 8) | ((raw[i + 1] & 0xFC) << 3) | (raw[i + 2] >> 3)
        for i in range(0, len(raw), 3)
    ])
    return out.tobytes()


def detect_fb_device(preferred: str = "auto") -> str:
    if preferred and preferred != "auto":
        return preferred
    # On Raspberry Pi with 3.5" SPI TFT, /dev/fb1 is typically the TFT (fbtft/piscreen/waveshare35a)
    # while /dev/fb0 is HDMI or DRM. Check if fb1 exists and has ~480x320 resolution first.
    candidates = ["/dev/fb1", "/dev/fb0"]
    for dev in candidates:
        if os.path.exists(dev):
            name = os.path.basename(dev)
            vsize = Path(f"/sys/class/graphics/{name}/virtual_size")
            if vsize.exists():
                try:
                    w, h = [int(x) for x in vsize.read_text().strip().split(",")]
                    if (w == 480 and h == 320) or (w == 320 and h == 480):
                        return dev
                except Exception:
                    pass
    for dev in candidates:
        if os.path.exists(dev):
            return dev
    return "/dev/fb0"


class FramebufferDisplay:
    """Direct Linux framebuffer driver (/dev/fb1 or /dev/fb0) supporting 16bpp RGB565 and 32bpp BGRA."""

    def __init__(self, cfg: DisplayConfig):
        self.cfg = cfg
        self.dev_path = detect_fb_device(cfg.fb_device)
        self.width = cfg.width
        self.height = cfg.height
        self.rotation = cfg.rotation % 360
        self.backlight = BacklightController(cfg.backlight_gpio)

        self._fd = os.open(self.dev_path, os.O_RDWR)
        self.fb_w, self.fb_h, self.bpp, self.stride, self.smem_len = self._query_fb_info()
        map_size = self.smem_len if self.smem_len > 0 else self.stride * self.fb_h
        self._mm = mmap.mmap(self._fd, map_size, mmap.MAP_SHARED, mmap.PROT_WRITE | mmap.PROT_READ)

        # Hide blinking linux console cursor on tty1 if running on fbcon
        self._hide_cursor()
        print(
            f"[DISPLAY] Framebuffer {self.dev_path}: {self.fb_w}x{self.fb_h} "
            f"{self.bpp}bpp stride={self.stride} hw_backlight={self.backlight.has_hardware}"
        )

    def _query_fb_info(self) -> tuple[int, int, int, int, int]:
        fb_w, fb_h, bpp, stride, smem_len = self.width, self.height, 16, self.width * 2, 0
        try:
            vinfo = bytearray(160)
            fcntl.ioctl(self._fd, FBIOGET_VSCREENINFO, vinfo)
            xres, yres, _vx, _vy, _xo, _yo, bits_per_pixel = struct.unpack_from("7I", vinfo, 0)
            if xres > 0 and yres > 0:
                fb_w, fb_h, bpp = xres, yres, bits_per_pixel

            finfo = bytearray(68)
            fcntl.ioctl(self._fd, FBIOGET_FSCREENINFO, finfo)
            # fb_fix_screeninfo layout varies slightly between 32-bit (ARMv7) and 64-bit (AArch64)
            # Read line_length from sysfs stride if present, otherwise ioctl
            name = os.path.basename(self.dev_path)
            stride_file = Path(f"/sys/class/graphics/{name}/stride")
            if stride_file.exists():
                stride = int(stride_file.read_text().strip())
            else:
                stride = fb_w * (bpp // 8)
            smem_len = stride * fb_h
        except Exception:
            name = os.path.basename(self.dev_path)
            vsize = Path(f"/sys/class/graphics/{name}/virtual_size")
            bfile = Path(f"/sys/class/graphics/{name}/bits_per_pixel")
            if vsize.exists():
                fb_w, fb_h = [int(x) for x in vsize.read_text().strip().split(",")]
            if bfile.exists():
                bpp = int(bfile.read_text().strip())
            stride = fb_w * (bpp // 8)
            smem_len = stride * fb_h
        return fb_w, fb_h, bpp, stride, smem_len

    def _hide_cursor(self) -> None:
        for path in ("/sys/class/graphics/fbcon/cursor_blink",):
            try:
                Path(path).write_text("0\n")
            except Exception:
                pass

    def set_backlight(self, brightness_pct: int) -> bool:
        return self.backlight.set_brightness(brightness_pct)

    def present(self, img: Image.Image, brightness_pct: int = 100) -> None:
        frame = img
        if frame.mode != "RGB":
            frame = frame.convert("RGB")
        if self.rotation:
            frame = frame.rotate(-self.rotation, expand=True)
        if frame.size != (self.fb_w, self.fb_h):
            frame = frame.resize((self.fb_w, self.fb_h), Image.Resampling.BILINEAR)

        # Software night dimming fallback if hardware backlight PWM isn't wired
        if not self.backlight.has_hardware and brightness_pct < 99:
            frame = _apply_software_dim(frame, brightness_pct)

        row_bytes = self.fb_w * (self.bpp // 8)
        if self.bpp == 16:
            buf = _rgb_to_rgb565_bytes(frame)
        elif self.bpp == 32:
            buf = frame.convert("RGBA").tobytes("raw", "BGRA")
        elif self.bpp == 24:
            buf = frame.tobytes("raw", "BGR")
        else:
            buf = _rgb_to_rgb565_bytes(frame)

        self._mm.seek(0)
        if self.stride == row_bytes:
            self._mm.write(buf)
        else:
            # Copy row-by-row when framebuffer stride has padding
            pad = bytes(self.stride - row_bytes)
            mv = memoryview(buf)
            chunks = []
            for y in range(self.fb_h):
                off = y * row_bytes
                chunks.append(mv[off : off + row_bytes].tobytes())
                chunks.append(pad)
            self._mm.write(b"".join(chunks))

    def close(self) -> None:
        self.backlight.close()
        try:
            self._mm.close()
        except Exception:
            pass
        try:
            os.close(self._fd)
        except Exception:
            pass


class PygameDisplay:
    """SDL2 / Pygame display backend (works under X11, Wayland, KMSDRM, and desktop testing)."""

    def __init__(self, cfg: DisplayConfig, fullscreen: bool = False):
        import pygame  # type: ignore

        self._pygame = pygame
        self.width = cfg.width
        self.height = cfg.height
        self.backlight = BacklightController(cfg.backlight_gpio)
        pygame.init()
        flags = pygame.FULLSCREEN if fullscreen else 0
        self._screen = pygame.display.set_mode((self.width, self.height), flags)
        pygame.display.set_caption("Meteo SK 8.0 | Raspberry Pi 3.5\"")
        if fullscreen:
            pygame.mouse.set_visible(False)

    def set_backlight(self, brightness_pct: int) -> bool:
        return self.backlight.set_brightness(brightness_pct)

    def present(self, img: Image.Image, brightness_pct: int = 100) -> None:
        frame = img if img.mode == "RGB" else img.convert("RGB")
        if frame.size != (self.width, self.height):
            frame = frame.resize((self.width, self.height), Image.Resampling.BILINEAR)
        if not self.backlight.has_hardware and brightness_pct < 99:
            frame = _apply_software_dim(frame, brightness_pct)
        surf = self._pygame.image.frombuffer(frame.tobytes(), frame.size, "RGB")
        self._screen.blit(surf, (0, 0))
        self._pygame.display.flip()

    def close(self) -> None:
        self.backlight.close()
        try:
            self._pygame.quit()
        except Exception:
            pass


class HeadlessDisplay:
    """No-op / screenshot display backend for headless testing and CI."""

    def __init__(self, cfg: DisplayConfig, out_path: str | None = None):
        self.width = cfg.width
        self.height = cfg.height
        self.out_path = out_path
        self.last_frame: Image.Image | None = None

    def set_backlight(self, brightness_pct: int) -> bool:
        return False

    def present(self, img: Image.Image, brightness_pct: int = 100) -> None:
        frame = img if img.mode == "RGB" else img.convert("RGB")
        if brightness_pct < 99:
            frame = _apply_software_dim(frame, brightness_pct)
        self.last_frame = frame.copy()
        if self.out_path:
            frame.save(self.out_path)

    def close(self) -> None:
        pass


def create_display(cfg: DisplayConfig, fullscreen: bool = False) -> DisplayBackend:
    backend = (cfg.backend or "auto").lower()
    if backend == "headless":
        return HeadlessDisplay(cfg)
    if backend == "pygame":
        return PygameDisplay(cfg, fullscreen=fullscreen)
    if backend == "fbdev":
        return FramebufferDisplay(cfg)

    # Auto-detect: prefer fbdev if /dev/fb1 exists or DISPLAY is unset; otherwise try pygame -> fbdev -> headless
    if os.path.exists("/dev/fb1") or not os.environ.get("DISPLAY"):
        fb = detect_fb_device(cfg.fb_device)
        if os.path.exists(fb) and os.access(fb, os.R_OK | os.W_OK):
            try:
                return FramebufferDisplay(cfg)
            except Exception as exc:
                print(f"[DISPLAY] fbdev init failed ({exc}), trying pygame...")
    try:
        return PygameDisplay(cfg, fullscreen=fullscreen)
    except Exception as exc:
        print(f"[DISPLAY] pygame init failed ({exc}), falling back to headless.")
        return HeadlessDisplay(cfg)
