"""3D Printer Camera service (Xiaomi Smart Camera C100 via go2rtc RTSP, or HTTP MJPEG/JPEG)."""

from __future__ import annotations

import io
import json
import os
import select
import shutil
import socket
import subprocess
import time
import urllib.parse
import urllib.request

from PIL import Image, ImageOps

from ..config import PrinterCameraConfig
from ..constants import SCREEN_H, SCREEN_W, VIEW_PRINTER_CAM
from ..state import AppState
from .native_snapshot import capture


def _tcp_port_open(host: str, port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except Exception:
        return False


def _go2rtc_has_stream(stream_name: str, api_port: int = 1984) -> bool | None:
    """Returns True/False if local go2rtc API is reachable, or None if unreachable."""
    try:
        req = urllib.request.Request(f"http://127.0.0.1:{api_port}/api/streams", method="GET")
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
            if isinstance(data, dict):
                return stream_name in data
    except Exception:
        return None
    return None


class PrinterCameraWorker:
    """Streams live video from Xiaomi C100 (via go2rtc RTSP) or any HTTP MJPEG/JPEG source.

    Only connects while VIEW_PRINTER_CAM is visible; terminates immediately on view switch
    so go2rtc closes the Xiaomi CS2 session unless a time-lapse has explicitly requested a fresh frame.
    """

    def __init__(self, cfg: PrinterCameraConfig, state: AppState):
        self.cfg = cfg
        self.state = state
        self._native_attempted = 0.
        with self.state.lock:
            self.state.printer_camera_name = cfg.name or "3D Tlačiareň"

    def _set_status(self, msg: str) -> None:
        with self.state.lock:
            self.state.printer_camera.status = msg
            self.state.generation += 1

    def _native_pending(self) -> float:
        with self.state.lock:
            deadline=self.state.timelapse_capture_until
            if deadline>time.monotonic() and deadline!=self._native_attempted and not self.state.stop_event.is_set():
                return deadline
            return 0.

    def _is_active(self) -> bool:
        with self.state.lock:
            return (self.state.viewing(VIEW_PRINTER_CAM) or bool(self._native_pending())) and not self.state.stop_event.is_set()

    def _capture_native(self, deadline):
        self._native_attempted=deadline
        explicit=str(self.cfg.timelapse_stream_url or "").strip()
        url=explicit or (self.cfg.stream_url or "").strip()
        native=capture(url,deadline,self.cfg.rotate,explicit=bool(explicit))
        if native is None:return
        now=time.monotonic()
        # A late frame must not be assigned to the next print or retained after disabling.
        with self.state.lock:
            if now>=deadline or self.state.timelapse_capture_until!=deadline or self.state.stop_event.is_set():
                return
            self.state.timelapse_native_frame=native
            self.state.timelapse_native_ts=now
            # Keep the existing small live view independent. Native capture does
            # not send the full image through continuous display rendering.
            cam=self.state.printer_camera
            cam.frame_img=ImageOps.fit(native,(SCREEN_W,SCREEN_H),method=Image.Resampling.BILINEAR)
            cam.portal_frame_img=(native if native.width<=1920 and native.height<=1080 else ImageOps.contain(native,(1920,1080))) if self.state.portal_until.get(VIEW_PRINTER_CAM,0)>now else None
            cam.raw_size=native.size
            cam.last_frame_ts=now;cam.frame_count+=1;cam.found=True
            cam.status="LIVE";self.state.generation+=1

    def _publish_jpeg(self, jpg_bytes: bytes, *, already_fitted: bool = False) -> bool:
        try:
            with Image.open(io.BytesIO(jpg_bytes)) as source:
                if source.width*source.height>32_000_000:return False
                img=source.convert("RGB")
        except Exception:
            return False

        raw_sz = img.size
        if not already_fitted:
            rot = int(self.cfg.rotate) % 360
            if rot == 90:
                img = img.transpose(Image.Transpose.ROTATE_270)
            elif rot == 180:
                img = img.transpose(Image.Transpose.ROTATE_180)
            elif rot == 270:
                img = img.transpose(Image.Transpose.ROTATE_90)
        native=img
        if img.size != (SCREEN_W, SCREEN_H):
            img = ImageOps.fit(img, (SCREEN_W, SCREEN_H), method=Image.Resampling.BILINEAR)

        now = time.monotonic()
        with self.state.lock:
            cam = self.state.printer_camera
            if cam.last_frame_ts > 0:
                dt = now - cam.last_frame_ts
                if 0.02 < dt < 5.0:
                    inst_fps = 1.0 / dt
                    cam.fps = inst_fps if cam.fps <= 0.1 else (cam.fps * 0.72 + inst_fps * 0.28)
            cam.last_frame_ts = now
            cam.frame_count += 1
            cam.frame_img = img
            cam.portal_frame_img = (native if native.width<=1920 and native.height<=1080 else ImageOps.contain(native,(1920,1080))) if self.state.portal_until.get(VIEW_PRINTER_CAM,0)>now else None
            cam.raw_size = raw_sz
            cam.found = True
            cam.status = "LIVE"
            if self.state.view_id == VIEW_PRINTER_CAM and not self.state.launcher_open:
                self.state.generation += 1
        return True

    def _stream_ffmpeg_rtsp(self, url: str) -> None:
        if not shutil.which("ffmpeg"):
            self._set_status("Chýba ffmpeg (sudo apt install ffmpeg)")
            time.sleep(3.0)
            return

        parsed = urllib.parse.urlparse(url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or 8554
        if host in ("127.0.0.1", "localhost"):
            if not _tcp_port_open(host, port, timeout=1.0):
                self._set_status("Spusti ./setup_xiaomi_c100.sh (go2rtc)")
                time.sleep(2.5)
                return
            stream_name = (parsed.path or "").lstrip("/")
            if stream_name:
                has_stream = _go2rtc_has_stream(stream_name)
                if has_stream is False:
                    self._set_status(f"Pridaj '{stream_name}' v go2rtc (:1984)")
                    time.sleep(3.0)
                    return

        with self.state.lock:
            portal_hd=self.state.portal_until.get(VIEW_PRINTER_CAM,0)>time.monotonic()
        fps = min(3,max(1,int(self.cfg.fps or 6))) if portal_hd else max(1, min(15, int(self.cfg.fps or 6)))
        rot = int(self.cfg.rotate) % 360
        vf_parts: list[str] = []
        if rot == 90:
            vf_parts.append("transpose=1")
        elif rot == 180:
            vf_parts.append("hflip,vflip")
        elif rot == 270:
            vf_parts.append("transpose=2")
        if portal_hd:
            # Preserve the actual camera stream aspect and never upscale.
            vf_parts.append("scale='min(1920,iw)':'min(1080,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2")
        else:
            vf_parts.append(f"scale={SCREEN_W}:{SCREEN_H}:force_original_aspect_ratio=increase,crop={SCREEN_W}:{SCREEN_H}")
        vf = ",".join(vf_parts)

        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-rtsp_transport",
            "tcp",
            "-fflags",
            "nobuffer",
            "-flags",
            "low_delay",
            "-analyzeduration",
            "1500000",
            "-probesize",
            "1500000",
            "-i",
            url,
            "-an",
            "-sn",
            "-dn",
            "-vf",
            vf,
            "-r",
            str(fps),
            "-f",
            "image2pipe",
            "-vcodec",
            "mjpeg",
            "-q:v",
            "6",
            "pipe:1",
        ]

        self._set_status("Pripájam Xiaomi C100...")
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
        )
        assert proc.stdout is not None
        fd = proc.stdout.fileno()
        buf = bytearray()
        last_rx = time.monotonic()

        try:
            while self.state.viewing(VIEW_PRINTER_CAM) and not self._native_pending() and not self.state.stop_event.is_set() and not self.state.force_printer_cam_reconnect.is_set():
                with self.state.lock:
                    if portal_hd != (self.state.portal_until.get(VIEW_PRINTER_CAM,0)>time.monotonic()):break
                rlist, _, _ = select.select([fd], [], [], 0.25)
                if not rlist:
                    if proc.poll() is not None:
                        break
                    if time.monotonic() - last_rx > 12.0:
                        self._set_status("Timeout streamu — odpájam...")
                        break
                    continue

                chunk = os.read(fd, 16384)
                if not chunk:
                    break
                last_rx = time.monotonic()
                buf.extend(chunk)

                # Extract complete JPEG frames (SOI 0xFFD8 .. EOI 0xFFD9)
                while True:
                    soi = buf.find(b"\xff\xd8")
                    if soi < 0:
                        if len(buf) > 131072:
                            buf.clear()
                        break
                    if soi > 0:
                        del buf[:soi]
                    eoi = buf.find(b"\xff\xd9", 2)
                    if eoi < 0:
                        if len(buf) > 6*1024*1024:
                            buf.clear()
                        break
                    jpg = bytes(buf[: eoi + 2])
                    del buf[: eoi + 2]
                    self._publish_jpeg(jpg, already_fitted=True)
        finally:
            try:
                proc.terminate()
                proc.wait(timeout=1.5)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            try:
                proc.stdout.close()
            except Exception:
                pass
            if proc.stderr is not None:
                try:
                    err_txt = proc.stderr.read().decode("utf-8", errors="ignore").strip()
                    proc.stderr.close()
                    if err_txt and self._is_active():
                        first_line = err_txt.splitlines()[-1][:46]
                        self._set_status(f"Stream chyba: {first_line}")
                except Exception:
                    pass

    def _stream_http(self, url: str) -> None:
        self._set_status("Pripájam HTTP kameru...")
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "MeteoSK-RPi/8.0"})
            with urllib.request.urlopen(req, timeout=6.0) as resp:
                ctype = (resp.headers.get("Content-Type") or "").lower()
                if "multipart" in ctype:
                    buf = bytearray()
                    while self.state.viewing(VIEW_PRINTER_CAM) and not self._native_pending() and not self.state.stop_event.is_set() and not self.state.force_printer_cam_reconnect.is_set():
                        chunk = resp.read(8192)
                        if not chunk:
                            break
                        buf.extend(chunk)
                        while True:
                            soi = buf.find(b"\xff\xd8")
                            if soi < 0:
                                if len(buf) > 131072:
                                    buf.clear()
                                break
                            if soi > 0:
                                del buf[:soi]
                            eoi = buf.find(b"\xff\xd9", 2)
                            if eoi < 0:
                                if len(buf) > 6*1024*1024:
                                    buf.clear()
                                break
                            jpg = bytes(buf[: eoi + 2])
                            del buf[: eoi + 2]
                            self._publish_jpeg(jpg, already_fitted=False)
                else:
                    # Single JPEG snapshot endpoint — poll at configured FPS
                    data = resp.read()
                    if data:
                        self._publish_jpeg(data, already_fitted=False)
                    time.sleep(1.0 / max(1, min(10, int(self.cfg.fps or 4))))
        except Exception as exc:
            if self._is_active():
                self._set_status(f"HTTP chyba: {str(exc)[:34]}")
            time.sleep(2.0)

    def run_forever(self) -> None:
        while not self.state.stop_event.is_set():
            deadline=self._native_pending()
            if deadline:
                self._capture_native(deadline)
                continue
            if not self._is_active():
                self.state.printer_cam_wake.wait(timeout=0.35)
                self.state.printer_cam_wake.clear()
                continue

            if self.state.force_printer_cam_reconnect.is_set():
                self.state.force_printer_cam_reconnect.clear()

            url = (self.cfg.stream_url or "").strip()
            if not url:
                self._set_status("Nastav printer_camera.stream_url")
                time.sleep(2.0)
                continue

            if url.lower().startswith(("http://", "https://")):
                self._stream_http(url)
            else:
                self._stream_ffmpeg_rtsp(url)

            if self._is_active():
                time.sleep(1.2)
