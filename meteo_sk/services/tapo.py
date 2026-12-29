"""Standalone local TP-Link Tapo KLAP v2 controller (P100/P105/P110/P115) with UDP 20002 & LAN discovery."""

from __future__ import annotations

import base64
import concurrent.futures
import hashlib
import http.client
import json
import os
import socket
import struct
import time

from cryptography.hazmat.primitives import padding as sym_padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

from ..config import LocalCache, TapoConfig
from ..constants import MAX_TAPO, VIEW_TAPO
from ..state import AppState, TapoPlug


def _get_local_ip() -> str | None:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return None
    finally:
        s.close()


def _sha1(data: bytes) -> bytes:
    return hashlib.sha1(data).digest()


def _sha256(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


class KlapV2Session:
    """Pure-Python KLAP v2 encrypted local session for a single Tapo smart plug."""

    def __init__(self, ip: str, auth_hash: bytes):
        self.ip = ip
        self.auth_hash = auth_hash
        self.cookie: str = ""
        self.key: bytes = b""
        self.sig: bytes = b""
        self.iv_prefix: bytes = b""
        self.seq: int = 0
        self.valid: bool = False
        self.started_at: float = 0.0
        self.expire_sec: float = 1380.0

    def _post(self, path: str, body: bytes, timeout: float = 1.8) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection(self.ip, 80, timeout=timeout)
        try:
            hdrs = {
                "Content-Type": "application/octet-stream",
                "Connection": "close",
            }
            if self.cookie:
                hdrs["Cookie"] = self.cookie
            conn.request("POST", path, body=body, headers=hdrs)
            resp = conn.getresponse()
            data = resp.read()
            rh = {k.lower(): v for k, v in resp.getheaders()}
            return resp.status, rh, data
        except Exception:
            return -1, {}, b""
        finally:
            try:
                conn.close()
            except Exception:
                pass

    def _parse_cookie(self, hdr: str) -> None:
        for part in hdr.split(";"):
            p = part.strip()
            if p.upper().startswith("TP_SESSIONID="):
                self.cookie = p
            elif p.upper().startswith("TIMEOUT="):
                try:
                    t = int(p.split("=", 1)[1])
                    if t > 120:
                        self.expire_sec = float(t - 60)
                except Exception:
                    pass

    def handshake(self, timeout: float = 1.8) -> bool:
        self.valid = False
        self.cookie = ""
        local_seed = os.urandom(16)
        code, rh, resp = self._post("/app/handshake1", local_seed, timeout=timeout)
        if code != 200 or len(resp) < 48:
            return False
        self._parse_cookie(rh.get("set-cookie", ""))
        if not self.cookie:
            return False

        remote_seed = resp[:16]
        server_hash = resp[16:48]
        expected = _sha256(local_seed + remote_seed + self.auth_hash)
        if server_hash != expected:
            return False

        h2_body = _sha256(remote_seed + local_seed + self.auth_hash)
        code2, _, _ = self._post("/app/handshake2", h2_body, timeout=timeout)
        if code2 != 200:
            return False

        tail = local_seed + remote_seed + self.auth_hash
        self.key = _sha256(b"lsk" + tail)[:16]
        self.sig = _sha256(b"ldk" + tail)[:28]
        iv_hash = _sha256(b"iv" + tail)
        self.iv_prefix = iv_hash[:12]
        self.seq = struct.unpack(">i", iv_hash[12:16])[0]
        self.valid = True
        self.started_at = time.monotonic()
        return True

    def _encrypt(self, payload_json: str) -> bytes:
        # Increment signed 32-bit sequence
        self.seq = struct.unpack(">i", struct.pack(">I", (self.seq + 1) & 0xFFFFFFFF))[0]
        seq_be = struct.pack(">i", self.seq)
        iv = self.iv_prefix + seq_be

        padder = sym_padding.PKCS7(128).padder()
        padded = padder.update(payload_json.encode("utf-8")) + padder.finalize()
        cipher = Cipher(algorithms.AES(self.key), modes.CBC(iv))
        enc = cipher.encryptor()
        ct = enc.update(padded) + enc.finalize()
        sig = _sha256(self.sig + seq_be + ct)
        return sig + ct

    def _decrypt(self, resp: bytes) -> dict | None:
        if len(resp) < 48 or ((len(resp) - 32) % 16) != 0:
            return None
        seq_be = struct.pack(">i", self.seq)
        iv = self.iv_prefix + seq_be
        cipher = Cipher(algorithms.AES(self.key), modes.CBC(iv))
        dec = cipher.decryptor()
        padded = dec.update(resp[32:]) + dec.finalize()
        unpadder = sym_padding.PKCS7(128).unpadder()
        raw = unpadder.update(padded) + unpadder.finalize()
        return json.loads(raw.decode("utf-8", errors="replace"))

    def rpc(self, payload: dict, timeout: float = 2.0) -> dict | None:
        req_str = json.dumps(payload, separators=(",", ":"))
        for _ in range(3):
            if not self.valid or (time.monotonic() - self.started_at) >= self.expire_sec:
                if not self.handshake(timeout=timeout):
                    return None
            enc = self._encrypt(req_str)
            code, _, resp = self._post(f"/app/request?seq={self.seq}", enc, timeout=timeout)
            if code == 200:
                try:
                    data = self._decrypt(resp)
                    if data is not None:
                        self.started_at = time.monotonic()
                        return data
                except Exception:
                    pass
            self.valid = False
            if code not in (403, -1):
                break
            time.sleep(0.05)
        return None


class TapoWorker:
    """Discovers, polls, and toggles TP-Link Tapo smart plugs over LAN."""

    def __init__(self, cfg: TapoConfig, cache: LocalCache, state: AppState):
        self.cfg = cfg
        self.cache = cache
        self.state = state
        self.sessions: dict[str, KlapV2Session] = {}
        self.auth_hash: bytes = b""

        if cfg.email and cfg.password:
            self.auth_hash = _sha256(_sha1(cfg.email.encode("utf-8")) + _sha1(cfg.password.encode("utf-8")))
            with state.lock:
                state.tapo.auth_ready = True
                state.tapo.status = "Pripravené"
        else:
            with state.lock:
                state.tapo.auth_ready = False
                state.tapo.status = "Doplň Tapo účet v config.json"

    def _get_session(self, ip: str) -> KlapV2Session:
        sess = self.sessions.get(ip)
        if sess is None:
            sess = KlapV2Session(ip, self.auth_hash)
            self.sessions[ip] = sess
        return sess

    def _decode_nickname(self, b64_str: str, ip: str) -> str:
        if b64_str:
            try:
                name = base64.b64decode(b64_str).decode("utf-8", errors="ignore").strip()
                if name:
                    return name[:20]
            except Exception:
                pass
        return f"Tapo {ip.split('.')[-1]}"

    def _fetch_info(self, plug: TapoPlug, timeout: float = 1.8) -> bool:
        sess = self._get_session(plug.ip)
        res = sess.rpc({"method": "get_device_info"}, timeout=timeout)
        if not res or res.get("error_code") != 0:
            plug.online = False
            return False
        info = res.get("result") or {}
        plug.online = True
        plug.is_on = bool(info.get("device_on", False))
        plug.name = self._decode_nickname(str(info.get("nickname") or ""), plug.ip)
        plug.model = str(info.get("model") or "")[:10]
        plug.mac = str(info.get("mac") or "")[:20]
        return True

    def _fetch_energy(self, plug: TapoPlug) -> None:
        if plug.power_probed and not plug.has_power:
            return
        sess = self._get_session(plug.ip)
        res = sess.rpc({"method": "get_energy_usage"}, timeout=1.5)
        plug.power_probed = True
        if res and res.get("error_code") == 0 and isinstance(res.get("result"), dict):
            r = res["result"]
            if "current_power" in r:
                plug.has_power = True
                plug.power_mw = max(0, int(r.get("current_power") or 0))
            if "today_energy" in r:
                plug.today_wh = max(0, int(r.get("today_energy") or 0))
        else:
            plug.has_power = False

    def _set_power(self, plug: TapoPlug, on: bool) -> bool:
        sess = self._get_session(plug.ip)
        payload: dict = {"method": "set_device_info", "params": {"device_on": on}}
        if plug.mac:
            payload["terminalUUID"] = plug.mac
            payload["requestTimeMils"] = int(time.time() * 1000)
        res = sess.rpc(payload, timeout=2.0)
        if res and res.get("error_code") in (0, -1301):
            plug.online = True
            plug.is_on = on
            if not on:
                plug.power_mw = 0
            return True
        return False

    def _register_ip(self, ip: str, timeout: float = 1.5) -> bool:
        with self.state.lock:
            if len(self.state.tapo.plugs) >= MAX_TAPO:
                return False
            if any(p.ip == ip for p in self.state.tapo.plugs):
                return True

        cand = TapoPlug(ip=ip)
        if not self._fetch_info(cand, timeout=timeout):
            return False
        self._fetch_energy(cand)
        with self.state.lock:
            if len(self.state.tapo.plugs) < MAX_TAPO and not any(p.ip == ip for p in self.state.tapo.plugs):
                self.state.tapo.plugs.append(cand)
                self.state.generation += 1
        return True

    def _discover_udp_20002(self, my_ip: str) -> list[str]:
        # TP-Link TDP v2 broadcast discovery packet (port 20002)
        probe = bytes([
            0x02, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x00,
            0x00, 0x00, 0x00, 0x00, 0x46, 0x3C, 0xB5, 0xD3,
        ])
        prefix = ".".join(my_ip.split(".")[:3])
        targets = [("255.255.255.255", 20002), (f"{prefix}.255", 20002)]
        found: list[str] = []
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.settimeout(0.45)
            for _ in range(3):
                for t in targets:
                    try:
                        sock.sendto(probe, t)
                    except Exception:
                        pass
                t0 = time.monotonic()
                while time.monotonic() - t0 < 0.45:
                    try:
                        data, addr = sock.recvfrom(2048)
                    except socket.timeout:
                        break
                    rip = addr[0]
                    body = data[16:].decode("utf-8", errors="ignore") if len(data) > 16 else ""
                    if "IPCAMERA" in body.upper():
                        continue
                    if rip not in found:
                        found.append(rip)
        except Exception:
            pass
        finally:
            sock.close()
        return found

    def discover(self, force_scan: bool = False) -> None:
        if not self.auth_hash:
            return
        with self.state.lock:
            self.state.tapo.scanning = True
            if force_scan:
                self.state.tapo.plugs = []
                self.sessions.clear()
            self.state.tapo.status = "Hľadám zásuvky..."
            self.state.generation += 1

        # 1. Fixed config IPs
        if self.cfg.plug_ips:
            for ip in self.cfg.plug_ips[:MAX_TAPO]:
                self._register_ip(ip, timeout=1.6)
            with self.state.lock:
                self.state.tapo.scanned = True
                self.state.tapo.scanning = False
                self.state.tapo.status = "Pripravené" if self.state.tapo.plugs else "Neodpovedá / 3rd party OFF"
                self.state.generation += 1
            return

        # 2. Cached IPs
        if not force_scan:
            cached_ips = self.cache.get("tapo_ips", [])
            if isinstance(cached_ips, list) and cached_ips:
                for ip in cached_ips[:MAX_TAPO]:
                    self._register_ip(str(ip), timeout=1.4)
                if self.state.tapo.plugs:
                    with self.state.lock:
                        self.state.tapo.scanned = True
                        self.state.tapo.scanning = False
                        self.state.tapo.status = "Pripravené"
                        self.state.generation += 1
                    return

        my_ip = _get_local_ip()
        if not my_ip:
            with self.state.lock:
                self.state.tapo.scanning = False
                self.state.tapo.status = "Čakám na sieť..."
                self.state.generation += 1
            return

        # 3. UDP 20002 TDP v2 broadcast
        cam_ip = self.state.camera.ip
        for ip in self._discover_udp_20002(my_ip):
            if ip != cam_ip:
                self._register_ip(ip, timeout=1.5)

        # 4. Fast parallel LAN TCP port 80 fallback scan if needed
        if len(self.state.tapo.plugs) < MAX_TAPO:
            prefix = ".".join(my_ip.split(".")[:3])
            known = {p.ip for p in self.state.tapo.plugs} | {my_ip, cam_ip}

            def probe_port80(host: int) -> str | None:
                ip = f"{prefix}.{host}"
                if ip in known:
                    return None
                s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                s.settimeout(0.22)
                try:
                    if s.connect_ex((ip, 80)) == 0:
                        return ip
                except Exception:
                    pass
                finally:
                    s.close()
                return None

            open_ips: list[str] = []
            with concurrent.futures.ThreadPoolExecutor(max_workers=32) as ex:
                for res in ex.map(probe_port80, range(1, 255)):
                    if res:
                        open_ips.append(res)
            for ip in open_ips:
                if len(self.state.tapo.plugs) >= MAX_TAPO:
                    break
                self._register_ip(ip, timeout=1.3)

        if self.state.tapo.plugs:
            self.cache.set("tapo_ips", [p.ip for p in self.state.tapo.plugs])

        with self.state.lock:
            self.state.tapo.scanned = True
            self.state.tapo.scanning = False
            self.state.tapo.status = "Pripravené" if self.state.tapo.plugs else "Zásuvky nenájdené"
            self.state.generation += 1

    def _process_pending_cmds(self) -> None:
        with self.state.lock:
            pending = [(i, p.ip, p.target_on, p.mac, p.has_power) for i, p in enumerate(self.state.tapo.plugs) if p.pending_cmd]
        for idx, ip, target_on, mac, has_power in pending:
            tmp = TapoPlug(ip=ip, mac=mac, has_power=has_power, power_probed=True)
            ok = self._set_power(tmp, target_on)
            if ok and has_power:
                self._fetch_energy(tmp)
            with self.state.lock:
                if idx < len(self.state.tapo.plugs) and self.state.tapo.plugs[idx].ip == ip:
                    plug = self.state.tapo.plugs[idx]
                    plug.online = tmp.online
                    if ok:
                        plug.is_on = tmp.is_on
                        plug.power_mw = tmp.power_mw
                        plug.today_wh = tmp.today_wh
                    if plug.target_on == target_on:
                        plug.pending_cmd = False
                    self.state.generation += 1

    def _poll_all(self) -> None:
        with self.state.lock:
            ips = [(i, p.ip, p.power_probed, p.has_power) for i, p in enumerate(self.state.tapo.plugs)]
        for idx, ip, probed, has_power in ips:
            if self.state.tapo_cmd_event.is_set():
                self.state.tapo_cmd_event.clear()
                self._process_pending_cmds()
            tmp = TapoPlug(ip=ip, power_probed=probed, has_power=has_power)
            if self._fetch_info(tmp, timeout=1.6):
                self._fetch_energy(tmp)
            with self.state.lock:
                if idx < len(self.state.tapo.plugs) and self.state.tapo.plugs[idx].ip == ip:
                    plug = self.state.tapo.plugs[idx]
                    if not plug.pending_cmd:
                        plug.online = tmp.online
                        plug.is_on = tmp.is_on
                        if tmp.name:
                            plug.name = tmp.name
                        if tmp.model:
                            plug.model = tmp.model
                        if tmp.mac:
                            plug.mac = tmp.mac
                        plug.has_power = tmp.has_power
                        plug.power_probed = tmp.power_probed
                        plug.power_mw = tmp.power_mw
                        plug.today_wh = tmp.today_wh
                        self.state.generation += 1

    def run_forever(self) -> None:
        next_poll = 0.0
        while not self.state.stop_event.is_set():
            if not self.auth_hash:
                self.state.stop_event.wait(2.0)
                continue

            if self.state.tapo_cmd_event.is_set():
                self.state.tapo_cmd_event.clear()
                self._process_pending_cmds()

            if self.state.force_tapo_rescan.is_set():
                self.state.force_tapo_rescan.clear()
                self.discover(force_scan=True)
                next_poll = time.monotonic() + 8.0
                continue

            on_tapo_view = (self.state.view_id == VIEW_TAPO and not self.state.launcher_open)
            if on_tapo_view and not self.state.tapo.scanned:
                self.discover(force_scan=False)
                next_poll = time.monotonic() + 8.0
                continue

            if on_tapo_view and (self.state.force_tapo_refresh.is_set() or time.monotonic() >= next_poll):
                self.state.force_tapo_refresh.clear()
                if self.state.tapo.plugs:
                    self._poll_all()
                next_poll = time.monotonic() + 8.0

            self.state.tapo_cmd_event.wait(timeout=0.25)
