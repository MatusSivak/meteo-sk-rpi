"""IP Camera service (Hikvision / HiLook / Annke ISAPI) with Digest/Basic auth, SADP/ONVIF/LAN discovery & MJPEG."""

from __future__ import annotations

import base64
import concurrent.futures
import hashlib
import http.client
import io
import os
import re
import socket
import time

from PIL import Image, ImageOps

from ..config import CameraConfig, LocalCache
from ..constants import SCREEN_H, SCREEN_W, VIEW_CAMERA
from ..state import AppState


def _get_local_ip() -> str | None:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return None
    finally:
        s.close()


def _extract_xml_tag(xml: str, tag: str) -> str:
    m = re.search(rf"<{tag}>([^<]+)</{tag}>", xml)
    return m.group(1).strip() if m else ""


def _replace_xml_tag(xml: str, tag: str, val: str) -> str:
    return re.sub(rf"<{tag}>[^<]*</{tag}>", f"<{tag}>{val}</{tag}>", xml, count=1)


def _strip_xml_tag(xml: str, tag: str) -> str:
    return re.sub(rf"<{tag}>[^<]*</{tag}>\s*", "", xml)


class _DigestAuth:
    def __init__(self, user: str, password: str):
        self.user = user
        self.password = password
        self.is_basic = False
        self.realm = ""
        self.nonce = ""
        self.qop = ""
        self.nc = 0

    def reset(self) -> None:
        self.is_basic = False
        self.realm = ""
        self.nonce = ""
        self.qop = ""
        self.nc = 0

    def parse_challenge(self, headers: list[tuple[str, str]]) -> bool:
        chosen = ""
        for k, v in headers:
            if k.lower() != "www-authenticate":
                continue
            is_dig = v.lower().startswith("digest")
            is_sha = "sha-256" in v.lower()
            cur_dig = chosen.lower().startswith("digest")
            cur_sha = "sha-256" in chosen.lower()
            if not chosen or (is_dig and not is_sha) or (is_dig and not cur_dig) or (not is_sha and cur_sha):
                chosen = v
        if not chosen:
            return False
        if chosen.lower().startswith("basic"):
            self.is_basic = True
            self.nonce = ""
            return True
        if "digest" not in chosen.lower():
            return False
        self.is_basic = False
        realm = re.search(r'realm="([^"]+)"', chosen)
        nonce = re.search(r'nonce="([^"]+)"', chosen)
        qop = re.search(r'qop="?([^",]+)"?', chosen)
        self.realm = realm.group(1) if realm else ""
        self.nonce = nonce.group(1) if nonce else ""
        self.qop = "auth" if (qop and "auth" in qop.group(1)) else ""
        self.nc = 0
        return bool(self.nonce)

    def build_header(self, uri: str, method: str = "GET") -> str | None:
        if self.is_basic:
            tok = base64.b64encode(f"{self.user}:{self.password}".encode()).decode()
            return f"Basic {tok}"
        if not self.nonce:
            return None
        ha1 = hashlib.md5(f"{self.user}:{self.realm}:{self.password}".encode()).hexdigest()
        ha2 = hashlib.md5(f"{method}:{uri}".encode()).hexdigest()
        if self.qop:
            self.nc += 1
            nc_hex = f"{self.nc:08x}"
            cnonce = os.urandom(4).hex()
            resp = hashlib.md5(f"{ha1}:{self.nonce}:{nc_hex}:{cnonce}:{self.qop}:{ha2}".encode()).hexdigest()
            return (
                f'Digest username="{self.user}", realm="{self.realm}", nonce="{self.nonce}", '
                f'uri="{uri}", qop={self.qop}, nc={nc_hex}, cnonce="{cnonce}", response="{resp}"'
            )
        resp = hashlib.md5(f"{ha1}:{self.nonce}:{ha2}".encode()).hexdigest()
        return (
            f'Digest username="{self.user}", realm="{self.realm}", nonce="{self.nonce}", '
            f'uri="{uri}", response="{resp}"'
        )


class CameraWorker:
    """Manages IP camera discovery and live MJPEG/snapshot streaming."""

    def __init__(self, cfg: CameraConfig, cache: LocalCache, state: AppState):
        self.cfg = cfg
        self.cache = cache
        self.state = state
        self.auth = _DigestAuth(cfg.user, cfg.password)

    def _set_status(self, msg: str) -> None:
        with self.state.lock:
            self.state.camera.status = msg
            self.state.generation += 1

    def _is_active(self) -> bool:
        with self.state.lock:
            return self.state.viewing(VIEW_CAMERA) and not self.state.stop_event.is_set()

    def _request(
        self,
        ip: str,
        port: int,
        path: str,
        method: str = "GET",
        body: bytes | None = None,
        extra_headers: dict[str, str] | None = None,
        timeout: float = 4.0,
    ) -> tuple[int, dict[str, str], bytes]:
        for attempt in range(2):
            conn = http.client.HTTPConnection(ip, port, timeout=timeout)
            try:
                hdrs = {"User-Agent": "MeteoSK-RPi/8.0", "Connection": "close"}
                if extra_headers:
                    hdrs.update(extra_headers)
                ah = self.auth.build_header(path, method)
                if ah:
                    hdrs["Authorization"] = ah
                conn.request(method, path, body=body, headers=hdrs)
                resp = conn.getresponse()
                data = resp.read()
                code = resp.status
                r_hdrs = {k.lower(): v for k, v in resp.getheaders()}
                if code == 401 and attempt == 0 and self.auth.parse_challenge(resp.getheaders()):
                    continue
                return code, r_hdrs, data
            except Exception:
                return -1, {}, b""
            finally:
                try:
                    conn.close()
                except Exception:
                    pass
        return 401, {}, b""

    def _probe_mjpeg(self, ip: str, port: int) -> tuple[bool, int]:
        path = f"/ISAPI/Streaming/channels/{self.cfg.channel}/httpPreview"
        for attempt in range(2):
            conn = http.client.HTTPConnection(ip, port, timeout=2.5)
            try:
                hdrs = {"User-Agent": "MeteoSK-RPi/8.0", "Accept": "multipart/x-mixed-replace,*/*"}
                ah = self.auth.build_header(path, "GET")
                if ah:
                    hdrs["Authorization"] = ah
                conn.request("GET", path, headers=hdrs)
                resp = conn.getresponse()
                code = resp.status
                ctype = (resp.getheader("Content-Type") or "").lower()
                if code == 200 and "multipart" in ctype:
                    peek = resp.read(512)
                    if b"\xff\xd8" in peek or len(peek) > 20:
                        self._save_found(ip, port, path, is_mjpeg=True)
                        return True, 200
                    return False, 200
                if code == 401 and attempt == 0 and self.auth.parse_challenge(resp.getheaders()):
                    continue
                return False, code
            except Exception:
                return False, -1
            finally:
                try:
                    conn.close()
                except Exception:
                    pass
        return False, 401

    def _save_found(self, ip: str, port: int, path: str, is_mjpeg: bool) -> None:
        with self.state.lock:
            cam = self.state.camera
            cam.found = True
            cam.ip = ip
            cam.port = port
            cam.path = path
            cam.is_mjpeg = is_mjpeg
            cam.status = "LIVE"
            self.state.generation += 1
        self.cache.set("camera", {"ip": ip, "port": port, "path": path, "is_mjpeg": is_mjpeg})

    def _probe_host(self, ip: str, port: int) -> int:
        """Returns 1 if camera verified, -1 if auth failed, 0 otherwise."""
        self.auth.reset()
        ok, code = self._probe_mjpeg(ip, port)
        if ok:
            return 1
        if code == 401:
            return -1
        if code < 0:
            return 0

        # Check sub-stream XML and optionally switch to MJPEG
        ch = self.cfg.channel
        xml_path = f"/ISAPI/Streaming/channels/{ch}"
        code, _, data = self._request(ip, port, xml_path, timeout=2.5)
        sub_w = sub_h = 0
        if code == 200 and data:
            xml = data.decode("utf-8", errors="ignore")
            try:
                sub_w = int(_extract_xml_tag(xml, "videoResolutionWidth") or 0)
                sub_h = int(_extract_xml_tag(xml, "videoResolutionHeight") or 0)
            except Exception:
                sub_w = sub_h = 0
            codec = _extract_xml_tag(xml, "videoCodecType")
            if self.cfg.switch_sub_to_mjpeg and codec.upper() != "MJPEG" and "<videoCodecType>" in xml:
                new_xml = _replace_xml_tag(xml, "videoCodecType", "MJPEG")
                new_xml = _replace_xml_tag(new_xml, "maxFrameRate", "1500")
                new_xml = _replace_xml_tag(new_xml, "fixedQuality", "60")
                for tag in ("H264Profile", "H265Profile", "GovLength", "smoothing"):
                    new_xml = _strip_xml_tag(new_xml, tag)
                pcode, _, _ = self._request(
                    ip, port, xml_path, method="PUT",
                    body=new_xml.encode("utf-8"),
                    extra_headers={"Content-Type": "application/xml"},
                    timeout=4.0,
                )
                if pcode == 200:
                    time.sleep(0.4)
                    ok2, _ = self._probe_mjpeg(ip, port)
                    if ok2:
                        return 1

        # Snapshot fallback endpoints (prefer crisp >= 480w on RPi 3B!)
        paths: list[str] = []
        if sub_w >= 480 and sub_h >= 320:
            paths.append(
                f"/ISAPI/Streaming/channels/{ch}/picture?snapShotImageType=JPEG"
                f"&videoResolutionWidth={sub_w}&videoResolutionHeight={sub_h}"
            )
        paths.extend([
            f"/ISAPI/Streaming/channels/{ch}/picture?snapShotImageType=JPEG&videoResolutionWidth=640&videoResolutionHeight=480",
            f"/ISAPI/Streaming/channels/{ch}/picture",
            "/ISAPI/Streaming/channels/101/picture?snapShotImageType=JPEG&videoResolutionWidth=640&videoResolutionHeight=360",
            "/ISAPI/Streaming/channels/101/picture",
            "/ISAPI/Streaming/channels/1/picture",
        ])

        for p in dict.fromkeys(paths):
            scode, _, sdata = self._request(ip, port, p, timeout=4.0)
            if scode == 401:
                return -1
            if scode == 200 and len(sdata) > 200 and sdata[:2] == b"\xff\xd8":
                self._save_found(ip, port, p, is_mjpeg=False)
                return 1
        return 0

    def _discover_sadp(self) -> tuple[str, int] | None:
        probe = (
            b'<?xml version="1.0" encoding="utf-8"?>'
            b"<Probe><Uuid>11223344-5566-7788-99AA-BBCCDDEEFF00</Uuid><Types>inquiry</Types></Probe>"
        )
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.settimeout(0.7)
            for _ in range(2):
                sock.sendto(probe, ("239.255.255.250", 37020))
                t0 = time.monotonic()
                while time.monotonic() - t0 < 0.7:
                    try:
                        data, _ = sock.recvfrom(2048)
                    except socket.timeout:
                        break
                    txt = data.decode("utf-8", errors="ignore")
                    ip = _extract_xml_tag(txt, "IPv4Address")
                    if ip:
                        prt = int(_extract_xml_tag(txt, "HttpPort") or self.cfg.port)
                        return ip, prt or self.cfg.port
        except Exception:
            pass
        finally:
            sock.close()
        return None

    def _discover_onvif(self) -> tuple[str, int] | None:
        probe = (
            b'<?xml version="1.0" encoding="UTF-8"?>'
            b'<e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope" '
            b'xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing" '
            b'xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" '
            b'xmlns:dn="http://www.onvif.org/ver10/network/wsdl">'
            b"<e:Header><w:MessageID>uuid:22334455-6677-8899-aabb-ccddeeff0011</w:MessageID>"
            b"<w:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To>"
            b"<w:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action></e:Header>"
            b"<e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body></e:Envelope>"
        )
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.settimeout(0.9)
            sock.sendto(probe, ("239.255.255.250", 3702))
            t0 = time.monotonic()
            while time.monotonic() - t0 < 0.9:
                try:
                    data, _ = sock.recvfrom(4096)
                except socket.timeout:
                    break
                txt = data.decode("utf-8", errors="ignore")
                m = re.search(r"http://(\d+\.\d+\.\d+\.\d+)(?::(\d+))?", txt)
                if m:
                    return m.group(1), int(m.group(2) or self.cfg.port)
        except Exception:
            pass
        finally:
            sock.close()
        return None

    def _discover_subnet(self) -> int:
        my_ip = _get_local_ip()
        if not my_ip:
            return 0
        prefix = ".".join(my_ip.split(".")[:3])
        self._set_status(f"Skenujem {prefix}.0/24...")

        def check_port(host: int) -> str | None:
            ip = f"{prefix}.{host}"
            if ip == my_ip or not self._is_active():
                return None
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            s.settimeout(0.22)
            try:
                if s.connect_ex((ip, self.cfg.port)) == 0:
                    return ip
            except Exception:
                pass
            finally:
                s.close()
            return None

        open_ips: list[str] = []
        with concurrent.futures.ThreadPoolExecutor(max_workers=32) as ex:
            for res in ex.map(check_port, range(1, 255)):
                if res:
                    open_ips.append(res)

        for ip in open_ips:
            if not self._is_active():
                return 0
            r = self._probe_host(ip, self.cfg.port)
            if r != 0:
                return r
        return 0

    def discover(self) -> bool:
        if not self.cfg.password:
            self._set_status("Doplň heslo kamery v config.json")
            return False

        # 0. Configured IP
        if self.cfg.ip and len(self.cfg.ip) >= 7:
            self._set_status("Pripájam kameru...")
            r = self._probe_host(self.cfg.ip, self.cfg.port)
            if r == 1:
                return True
            if r < 0:
                self._set_status("Over meno / heslo kamery")
                return False

        # 1. Cached IP
        cached = self.cache.get("camera")
        if isinstance(cached, dict) and cached.get("ip"):
            self._set_status("Overujem uloženú IP...")
            r = self._probe_host(str(cached["ip"]), int(cached.get("port", self.cfg.port)))
            if r == 1:
                return True
            if r < 0:
                self._set_status("Over meno / heslo kamery")
                return False

        # 2. SADP
        if not self._is_active():
            return False
        self._set_status("Hľadám SADP...")
        found = self._discover_sadp()
        if found:
            r = self._probe_host(*found)
            if r == 1:
                return True
            if r < 0:
                self._set_status("Over meno / heslo kamery")
                return False

        # 3. ONVIF
        if not self._is_active():
            return False
        self._set_status("Hľadám ONVIF...")
        found = self._discover_onvif()
        if found:
            r = self._probe_host(*found)
            if r == 1:
                return True
            if r < 0:
                self._set_status("Over meno / heslo kamery")
                return False

        # 4. Subnet scan
        if not self._is_active():
            return False
        r = self._discover_subnet()
        if r == 1:
            return True
        if r < 0:
            self._set_status("Over meno / heslo kamery")
            return False
        self._set_status("Kamera nenájdená")
        return False

    def _publish_jpeg(self, jpeg_bytes: bytes) -> bool:
        try:
            with Image.open(io.BytesIO(jpeg_bytes)) as source:
                if source.width*source.height>32_000_000:return False
                img=source.convert("RGB")
            raw_size = img.size
            fitted = ImageOps.fit(img, (SCREEN_W, SCREEN_H), method=Image.Resampling.BILINEAR)
            now = time.monotonic()
            with self.state.lock:
                cam = self.state.camera
                if cam.last_frame_ts > 0 and now > cam.last_frame_ts:
                    inst = min(60.0, 1.0 / max(0.001, now - cam.last_frame_ts))
                    cam.fps = inst if cam.fps == 0 else (cam.fps * 0.75 + inst * 0.25)
                cam.last_frame_ts = now
                cam.frame_count += 1
                cam.frame_img = fitted
                cam.portal_frame_img = (img if img.width<=1920 and img.height<=1080 else ImageOps.contain(img,(1920,1080))) if self.state.portal_until.get(VIEW_CAMERA,0)>now else None
                cam.raw_size = raw_size
                cam.status = "LIVE"
                if self.state.view_id == VIEW_CAMERA and not self.state.launcher_open:
                    self.state.generation += 1
            return True
        except Exception:
            return False

    def _stream_mjpeg_loop(self) -> None:
        with self.state.lock:
            ip, port, path = self.state.camera.ip, self.state.camera.port, self.state.camera.path

        conn = http.client.HTTPConnection(ip, port, timeout=6.0)
        try:
            for attempt in range(2):
                hdrs = {"User-Agent": "MeteoSK-RPi/8.0", "Accept": "multipart/x-mixed-replace,*/*"}
                ah = self.auth.build_header(path, "GET")
                if ah:
                    hdrs["Authorization"] = ah
                conn.request("GET", path, headers=hdrs)
                resp = conn.getresponse()
                if resp.status == 401 and attempt == 0 and self.auth.parse_challenge(resp.getheaders()):
                    resp.read()
                    continue
                if resp.status != 200:
                    return
                buf = bytearray()
                while self._is_active() and not self.state.force_cam_rescan.is_set():
                    chunk = resp.read(8192)
                    if not chunk:
                        break
                    buf.extend(chunk)
                    while True:
                        soi = buf.find(b"\xff\xd8")
                        if soi < 0:
                            if len(buf) > 4:
                                del buf[:-2]
                            break
                        eoi = buf.find(b"\xff\xd9", soi + 2)
                        if eoi < 0:
                            if soi > 0:
                                del buf[:soi]
                            break
                        frame = bytes(buf[soi : eoi + 2])
                        del buf[: eoi + 2]
                        self._publish_jpeg(frame)
                return
        except Exception:
            return
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _fetch_snapshot_once(self) -> bool:
        with self.state.lock:
            ip, port, path = self.state.camera.ip, self.state.camera.port, self.state.camera.path
        code, _, data = self._request(ip, port, path, timeout=5.0)
        if code == 200 and len(data) > 200 and data[:2] == b"\xff\xd8":
            return self._publish_jpeg(data)
        return False

    def run_forever(self) -> None:
        next_scan = 0.0
        fails = 0
        while not self.state.stop_event.is_set():
            if not self._is_active():
                self.state.cam_wake.wait(timeout=0.25)
                self.state.cam_wake.clear()
                continue

            if self.state.force_cam_rescan.is_set():
                self.state.force_cam_rescan.clear()
                self.cache.delete("camera")
                with self.state.lock:
                    self.state.camera.found = False
                    self.state.camera.frame_img = None
                    self.state.camera.portal_frame_img = None
                next_scan = 0.0
                fails = 0

            if not self.state.camera.found:
                now = time.monotonic()
                if now >= next_scan:
                    if not self.discover():
                        next_scan = time.monotonic() + 20.0
                else:
                    time.sleep(0.25)
                continue

            if self.state.camera.is_mjpeg:
                self._stream_mjpeg_loop()
                if self._is_active():
                    fails += 1
                    if fails >= 4:
                        with self.state.lock:
                            self.state.camera.found = False
                        fails = 0
                        next_scan = time.monotonic() + 2.0
                    else:
                        time.sleep(0.5)
            else:
                if self._fetch_snapshot_once():
                    fails = 0
                    time.sleep(0.05)
                else:
                    fails += 1
                    if fails >= 8:
                        with self.state.lock:
                            self.state.camera.found = False
                        fails = 0
                        next_scan = time.monotonic() + 2.0
                    else:
                        time.sleep(0.4)
