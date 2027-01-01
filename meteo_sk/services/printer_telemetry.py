"""3D Printer live telemetry service for Creality Ender-3 V3 Plus / K1 / K2 (WS :9999) and Moonraker (:7125)."""

from __future__ import annotations

import base64
import concurrent.futures
import json
import math
import os
import select
import socket
import struct
import time
import urllib.parse
import urllib.request
from typing import Any

from ..config import LocalCache, PrinterCameraConfig
from ..constants import VIEW_PRINTER_CAM
from ..state import AppState, PrinterStatus


def _get_local_ip() -> str | None:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return None
    finally:
        s.close()


def _to_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _to_int(val: Any, default: int = 0) -> int:
    try:
        return int(round(float(val)))
    except (TypeError, ValueError):
        return default


def _optional_layer(value):
    """Distinguish unavailable telemetry from a legitimate layer zero."""
    if type(value) is bool:return None
    try:
        n=float(value)
        if math.isfinite(n) and n.is_integer() and 0<=n<=1000000:return int(n)
    except (ValueError,TypeError,OverflowError):pass
    return None

def _clean_filename(raw: str) -> str:
    if not raw:
        return ""
    name = raw.replace("\\", "/").rsplit("/", 1)[-1].strip()
    for ext in (".gcode", ".gco", ".ufp", ".3mf"):
        if name.lower().endswith(ext):
            name = name[: -len(ext)]
            break
    return name


class _SimpleWS:
    """Zero-dependency RFC 6455 WebSocket client for Creality port 9999."""

    def __init__(self, host: str, port: int = 9999, path: str = "/", timeout: float = 4.0):
        self.host = host
        self.port = port
        self.path = path
        self.sock = socket.create_connection((host, port), timeout=timeout)
        self.sock.settimeout(timeout)
        self._buf = bytearray()
        self._handshake()

    def _handshake(self) -> None:
        key = base64.b64encode(os.urandom(16)).decode("ascii")
        req = (
            f"GET {self.path} HTTP/1.1\r\n"
            f"Host: {self.host}:{self.port}\r\n"
            f"Upgrade: websocket\r\n"
            f"Connection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\n"
            f"Sec-WebSocket-Version: 13\r\n"
            f"Origin: http://{self.host}\r\n\r\n"
        ).encode("ascii")
        self.sock.sendall(req)

        resp = bytearray()
        while b"\r\n\r\n" not in resp:
            chunk = self.sock.recv(2048)
            if not chunk:
                raise ConnectionError("WebSocket handshake closed")
            resp.extend(chunk)
            if len(resp) > 16384:
                raise ConnectionError("WebSocket handshake too large")

        hdr_end = resp.index(b"\r\n\r\n") + 4
        head = resp[:hdr_end].decode("utf-8", errors="ignore")
        if " 101 " not in head.splitlines()[0]:
            raise ConnectionError(f"WebSocket rejected: {head.splitlines()[0]}")
        if hdr_end < len(resp):
            self._buf.extend(resp[hdr_end:])

    def _recv_exact(self, n: int, timeout: float) -> bytes:
        deadline = time.monotonic() + timeout
        while len(self._buf) < n:
            rem = deadline - time.monotonic()
            if rem <= 0:
                raise TimeoutError()
            rlist, _, _ = select.select([self.sock], [], [], min(rem, 0.5))
            if not rlist:
                continue
            chunk = self.sock.recv(max(4096, n - len(self._buf)))
            if not chunk:
                raise ConnectionError("WebSocket EOF")
            self._buf.extend(chunk)
        out = bytes(self._buf[:n])
        del self._buf[:n]
        return out

    def send_frame(self, payload: bytes, opcode: int = 0x1) -> None:
        mask = os.urandom(4)
        length = len(payload)
        hdr = bytearray([0x80 | (opcode & 0x0F)])
        if length < 126:
            hdr.append(0x80 | length)
        elif length < 65536:
            hdr.append(0x80 | 126)
            hdr.extend(struct.pack("!H", length))
        else:
            hdr.append(0x80 | 127)
            hdr.extend(struct.pack("!Q", length))
        hdr.extend(mask)
        masked = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        self.sock.sendall(bytes(hdr) + masked)

    def send_text(self, text: str) -> None:
        self.send_frame(text.encode("utf-8"), opcode=0x1)

    def recv_text(self, timeout: float = 1.0) -> str | None:
        """Read one WebSocket text message, or return None on timeout."""
        if not self._buf:
            rlist, _, _ = select.select([self.sock], [], [], timeout)
            if not rlist:
                return None

        fragments: list[bytes] = []
        while True:
            hdr = self._recv_exact(2, timeout=max(timeout, 2.0))
            fin = (hdr[0] & 0x80) != 0
            opcode = hdr[0] & 0x0F
            masked = (hdr[1] & 0x80) != 0
            plen = hdr[1] & 0x7F
            if plen == 126:
                plen = struct.unpack("!H", self._recv_exact(2, 2.0))[0]
            elif plen == 127:
                plen = struct.unpack("!Q", self._recv_exact(8, 2.0))[0]
            mask = self._recv_exact(4, 2.0) if masked else b""
            data = self._recv_exact(plen, 3.0) if plen else b""
            if masked:
                data = bytes(b ^ mask[i & 3] for i, b in enumerate(data))

            if opcode == 0x8:  # Close
                raise ConnectionError("WebSocket closed by peer")
            if opcode == 0x9:  # Ping -> reply Pong
                self.send_frame(data, opcode=0xA)
                if not fragments:
                    return None
                continue
            if opcode == 0xA:  # Pong
                if not fragments:
                    return None
                continue
            if opcode in (0x1, 0x0):  # Text or continuation
                fragments.append(data)
                if fin:
                    return b"".join(fragments).decode("utf-8", errors="ignore")
            else:
                if fin and not fragments:
                    return None

    def close(self) -> None:
        try:
            self.sock.close()
        except Exception:
            pass


_CREALITY_STATE_MAP = {
    0: "idle",
    1: "printing",
    2: "complete",
    3: "error",
    4: "idle",      # aborted / stopped
    5: "paused",
    9: "preparing",
}


def apply_creality_payload(ps: PrinterStatus, data: dict[str, Any], now: float) -> bool:
    """Merge a partial or full Creality port-9999 JSON update into PrinterStatus.

    Returns True if a UI-significant field changed.
    """
    changed = False
    prior_state,prior_name=ps.state,ps.filename

    if not ps.online:
        ps.online = True
        changed = True

    if "model" in data and data["model"]:
        m = str(data["model"]).strip()
        if m and m != ps.model:
            ps.model = m
            changed = True

    if "printFileName" in data:
        fn = _clean_filename(str(data["printFileName"] or ""))
        if fn and fn != ps.filename:
            ps.filename = fn
            changed = True

    if "state" in data:
        st_code = _to_int(data["state"], -1)
        new_st = _CREALITY_STATE_MAP.get(st_code)
        if new_st and new_st != ps.state:
            ps.state = new_st
            if new_st == "complete":
                ps.progress = 100.0
                ps.time_left_s = 0
            elif new_st == "idle" and ps.progress >= 99.5:
                # Creality briefly reports state=2 (complete) for ~5s before reverting to 0;
                # clear stale active print counters cleanly.
                ps.time_left_s = 0
            changed = True

    if "printProgress" in data:
        prog = max(0.0, min(100.0, _to_float(data["printProgress"], ps.progress)))
        if ps.state == "complete" and prog == 0.0:
            pass  # keep 100% right after completion
        elif abs(prog - ps.progress) >= 0.1:
            ps.progress = prog
            changed = True

    if "printLeftTime" in data:
        left = max(0, _to_int(data["printLeftTime"], ps.time_left_s))
        if left != ps.time_left_s:
            ps.time_left_s = left
            changed = True

    if "printJobTime" in data:
        el = max(0, _to_int(data["printJobTime"], ps.time_elapsed_s))
        if el > 0 or ps.state == "idle":
            if el != ps.time_elapsed_s:
                ps.time_elapsed_s = el
                changed = True

    # Do not let a previous print's layer value masquerade as fresh telemetry.
    new_job=(ps.filename!=prior_name or (ps.state in ("printing","paused","preparing")
             and prior_state not in ("printing","paused","preparing","offline")))
    if new_job:
        ps.layer=0;ps.total_layers=0;ps.layer_updated_at=0.
    if "layer" in data:
        lay=_optional_layer(data["layer"])
        if lay is not None:
            if lay!=ps.layer:changed=True
            ps.layer=lay
            ps.layer_updated_at=now

    for key in ("TotalLayer", "totalLayer"):
        if key in data:
            tl = max(0, _to_int(data[key], ps.total_layers))
            if tl != ps.total_layers:
                ps.total_layers = tl
                changed = True

    if "nozzleTemp" in data:
        nt = _to_float(data["nozzleTemp"], ps.nozzle_temp)
        if abs(nt - ps.nozzle_temp) >= 0.5:
            ps.nozzle_temp = nt
            changed = True

    if "targetNozzleTemp" in data:
        ntt = _to_float(data["targetNozzleTemp"], ps.nozzle_target)
        if abs(ntt - ps.nozzle_target) >= 0.5:
            ps.nozzle_target = ntt
            changed = True

    for key in ("bedTemp0", "bedTemp"):
        if key in data:
            bt = _to_float(data[key], ps.bed_temp)
            if abs(bt - ps.bed_temp) >= 0.5:
                ps.bed_temp = bt
                changed = True
            break

    for key in ("targetBedTemp0", "targetBedTemp"):
        if key in data:
            btt = _to_float(data[key], ps.bed_target)
            if abs(btt - ps.bed_target) >= 0.5:
                ps.bed_target = btt
                changed = True
            break

    # Infer printing state if progress/time_left are active even when initial state packet was missed
    if ps.state in ("offline", "idle") and ps.time_left_s > 0 and 0.0 < ps.progress < 100.0:
        ps.state = "printing"
        changed = True

    ps.updated_at = now
    return changed


def _probe_moonraker(ip: str, port: int = 7125, timeout: float = 2.0) -> bool:
    try:
        url = f"http://{ip}:{port}/server/info"
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            if resp.status == 200:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
                return "result" in data and "klippy_state" in data["result"]
    except Exception:
        return False
    return False


def _probe_creality_ws(ip: str, port: int = 9999, timeout: float = 2.0) -> bool:
    ws: _SimpleWS | None = None
    try:
        ws = _SimpleWS(ip, port, timeout=timeout)
        # Creality immediately pushes a JSON status frame (or responds to heartbeat)
        ws.send_text(json.dumps({"ModeCode": "heart_beat", "msg": str(int(time.time() * 1000))}))
        msg = ws.recv_text(timeout=1.5)
        if msg and msg.lstrip().startswith("{"):
            return True
        return True  # Handshake succeeded on :9999
    except Exception:
        return False
    finally:
        if ws:
            ws.close()


def _tcp_open(ip: str, port: int, timeout: float = 0.25) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(timeout)
    try:
        return s.connect_ex((ip, port)) == 0
    except Exception:
        return False
    finally:
        s.close()


class PrinterTelemetryWorker:
    """Connects to Creality Ender-3 V3 Plus (WS :9999 or Moonraker :7125) and publishes live print status."""

    def __init__(self, cfg: PrinterCameraConfig, cache: LocalCache, state: AppState):
        self.cfg = cfg
        self.cache = cache
        self.state = state
        self._meta_cache: dict[str, int] = {}  # filename -> estimated_time (s) for Moonraker

    def _set_offline(self, note: str = "") -> None:
        with self.state.lock:
            ps = self.state.printer_status
            was_online = ps.online
            ps.online = False
            ps.state = "offline"
            ps.status_note = note
            if was_online or note:
                self.state.generation += 1

    def _probe_host(self, ip: str) -> tuple[str, int] | None:
        ptype = (self.cfg.printer_type or "auto").lower().strip()
        pport = int(self.cfg.printer_port or 0)

        if ptype == "moonraker":
            ports = [pport] if pport > 0 else [7125, 4408, 80]
            for prt in ports:
                if _probe_moonraker(ip, prt):
                    return "moonraker", prt
            return None

        if ptype == "creality":
            prt = pport if pport > 0 else 9999
            if _probe_creality_ws(ip, prt):
                return "creality_ws", prt
            return None

        # Auto: try Creality WS :9999 first (Ender-3 V3 Plus stock), then Moonraker :7125/:4408
        if pport > 0:
            if pport == 9999 and _probe_creality_ws(ip, pport):
                return "creality_ws", pport
            if _probe_moonraker(ip, pport):
                return "moonraker", pport
            if _probe_creality_ws(ip, pport):
                return "creality_ws", pport
            return None

        if _tcp_open(ip, 9999, 0.6) and _probe_creality_ws(ip, 9999, 2.0):
            return "creality_ws", 9999
        for prt in (7125, 4408):
            if _tcp_open(ip, prt, 0.6) and _probe_moonraker(ip, prt, 2.0):
                return "moonraker", prt
        return None

    def _discover(self) -> tuple[str, str, int] | None:
        # 1. Explicit IP in config.json
        cfg_ip = (self.cfg.printer_ip or "").strip()
        if cfg_ip:
            res = self._probe_host(cfg_ip)
            if res:
                return cfg_ip, res[0], res[1]
            return None

        # 2. Cached IP from previous session
        cached_ip = str(self.cache.get("printer_ip", "") or "").strip()
        if cached_ip:
            res = self._probe_host(cached_ip)
            if res:
                return cached_ip, res[0], res[1]

        # 3. Fast parallel /24 LAN scan for Creality (:9999) or Moonraker (:7125)
        my_ip = _get_local_ip()
        if not my_ip:
            return None
        parts = my_ip.split(".")
        if len(parts) != 4:
            return None
        prefix = ".".join(parts[:3])
        my_last = int(parts[3])

        candidates: list[str] = []

        def _check_host(last_octet: int) -> str | None:
            if self.state.stop_event.is_set():
                return None
            ip = f"{prefix}.{last_octet}"
            if _tcp_open(ip, 9999, 0.22) or _tcp_open(ip, 7125, 0.22):
                return ip
            return None

        with concurrent.futures.ThreadPoolExecutor(max_workers=36) as ex:
            futs = [ex.submit(_check_host, h) for h in range(1, 255) if h != my_last]
            for fut in concurrent.futures.as_completed(futs):
                hit = fut.result()
                if hit:
                    candidates.append(hit)

        for ip in candidates:
            res = self._probe_host(ip)
            if res:
                self.cache.set("printer_ip", ip)
                self.cache.set("printer_proto", res[0])
                self.cache.set("printer_port", res[1])
                print(f"[PRINTER] Discovered {res[0]} at {ip}:{res[1]}")
                return ip, res[0], res[1]
        return None

    def _run_creality_ws(self, ip: str, port: int) -> None:
        ws: _SimpleWS | None = None
        try:
            ws = _SimpleWS(ip, port, timeout=4.0)
            with self.state.lock:
                ps = self.state.printer_status
                ps.online = True
                ps.ip = ip
                ps.protocol = "creality_ws"
                ps.status_note = ""
                if ps.state == "offline":
                    ps.state = "idle"
                self.state.generation += 1

            # Request initial full status via heartbeat
            last_hb = 0.0
            last_bump = 0.0
            last_rx = time.monotonic()

            while not self.state.stop_event.is_set():
                now = time.monotonic()
                if now - last_hb >= 5.0:
                    ws.send_text(json.dumps({"ModeCode": "heart_beat", "msg": str(int(time.time() * 1000))}))
                    last_hb = now

                msg = ws.recv_text(timeout=0.6)
                if msg is None:
                    if time.monotonic() - last_rx > 22.0:
                        raise TimeoutError("Creality WS heartbeat timeout")
                    continue

                last_rx = time.monotonic()
                try:
                    payload = json.loads(msg)
                except Exception:
                    continue
                if not isinstance(payload, dict):
                    continue

                with self.state.lock:
                    prev_state = self.state.printer_status.state
                    prev_prog = int(self.state.printer_status.progress)
                    changed = apply_creality_payload(self.state.printer_status, payload, time.time())
                    important = (
                        self.state.printer_status.state != prev_state
                        or int(self.state.printer_status.progress) != prev_prog
                    )
                    if changed and (important or (now - last_bump) >= 1.0):
                        self.state.generation += 1
                        last_bump = now
        except Exception as exc:
            print(f"[PRINTER] Creality WS ({ip}:{port}) disconnected: {exc}")
            self._set_offline("Tlačiareň offline")
        finally:
            if ws:
                ws.close()

    def _fetch_moonraker_est_time(self, ip: str, port: int, filename: str) -> int:
        if not filename:
            return 0
        if filename in self._meta_cache:
            return self._meta_cache[filename]
        try:
            q = urllib.parse.quote(filename, safe="/")
            url = f"http://{ip}:{port}/server/files/metadata?filename={q}"
            with urllib.request.urlopen(url, timeout=2.5) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="ignore"))
                est = _to_int(data.get("result", {}).get("estimated_time", 0), 0)
                if est > 0:
                    self._meta_cache[filename] = est
                    return est
        except Exception:
            pass
        return 0

    def _run_moonraker(self, ip: str, port: int) -> None:
        fail_count = 0
        with self.state.lock:
            self.state.printer_status.ip = ip
            self.state.printer_status.protocol = "moonraker"

        while not self.state.stop_event.is_set():
            try:
                url = (
                    f"http://{ip}:{port}/printer/objects/query?"
                    "print_stats&virtual_sdcard&display_status&extruder&heater_bed"
                )
                with urllib.request.urlopen(url, timeout=3.0) as resp:
                    data = json.loads(resp.read().decode("utf-8", errors="ignore"))
                st = data.get("result", {}).get("status", {})
                pstats = st.get("print_stats", {}) or {}
                vsd = st.get("virtual_sdcard", {}) or {}
                dstat = st.get("display_status", {}) or {}
                ext = st.get("extruder", {}) or {}
                bed = st.get("heater_bed", {}) or {}

                raw_state = str(pstats.get("state", "standby") or "standby").lower()
                state_map = {
                    "printing": "printing",
                    "paused": "paused",
                    "complete": "complete",
                    "error": "error",
                    "cancelled": "idle",
                    "standby": "idle",
                }
                norm_state = state_map.get(raw_state, "idle")
                raw_fn = str(pstats.get("filename", "") or "")
                prog_frac = _to_float(dstat.get("progress", vsd.get("progress", 0.0)), 0.0)
                prog_pct = max(0.0, min(100.0, prog_frac * 100.0))
                elapsed = max(0, _to_int(pstats.get("print_duration", 0), 0))

                est_total = self._fetch_moonraker_est_time(ip, port, raw_fn) if raw_fn else 0
                if norm_state == "complete":
                    prog_pct = 100.0
                    left_s = 0
                elif est_total > 0 and elapsed > 0:
                    left_s = max(0, est_total - elapsed)
                elif prog_frac > 0.02 and elapsed > 20:
                    left_s = max(0, int(round(elapsed * (1.0 - prog_frac) / prog_frac)))
                else:
                    left_s = 0

                info = pstats.get("info", {}) or {}
                raw_layer=info.get("current_layer")
                if raw_layer is None:raw_layer=vsd.get("layer")
                layer=_optional_layer(raw_layer)
                total_layers = _to_int(info.get("total_layer") or vsd.get("layer_count") or 0, 0)

                with self.state.lock:
                    ps = self.state.printer_status
                    new_job=(ps.filename!=_clean_filename(raw_fn) or
                             (norm_state in ("printing","paused","preparing") and
                              ps.state not in ("printing","paused","preparing","offline")))
                    if new_job:ps.layer=0;ps.layer_updated_at=0.
                    ps.online = True
                    ps.state = norm_state
                    ps.filename = _clean_filename(raw_fn)
                    ps.progress = prog_pct
                    ps.time_elapsed_s = elapsed
                    ps.time_left_s = left_s
                    if layer is not None:
                        ps.layer=layer;ps.layer_updated_at=time.time()
                    ps.total_layers = total_layers
                    ps.nozzle_temp = _to_float(ext.get("temperature", 0.0))
                    ps.nozzle_target = _to_float(ext.get("target", 0.0))
                    ps.bed_temp = _to_float(bed.get("temperature", 0.0))
                    ps.bed_target = _to_float(bed.get("target", 0.0))
                    ps.updated_at = time.time()
                    ps.status_note = ""
                    self.state.generation += 1
                fail_count = 0
            except Exception as exc:
                fail_count += 1
                if fail_count >= 3:
                    print(f"[PRINTER] Moonraker ({ip}:{port}) unreachable: {exc}")
                    self._set_offline("Tlačiareň offline")
                    return

            on_view = self.state.view_id == VIEW_PRINTER_CAM and not self.state.launcher_open
            wait_s = 2.0 if on_view else 8.0
            self.state.stop_event.wait(wait_s)

    def run_forever(self) -> None:
        while not self.state.stop_event.is_set():
            found = self._discover()
            if not found:
                self._set_offline("Tlačiareň offline")
                # Retry faster when viewing 3D printer screen
                for _ in range(12):
                    if self.state.stop_event.is_set():
                        return
                    if self.state.view_id == VIEW_PRINTER_CAM and not self.state.launcher_open:
                        time.sleep(0.5)
                    else:
                        time.sleep(1.5)
                continue

            ip, proto, port = found
            if proto == "creality_ws":
                self._run_creality_ws(ip, port)
            else:
                self._run_moonraker(ip, port)

            if not self.state.stop_event.is_set():
                self.state.stop_event.wait(3.0)
