"""Opt-in local IPv4 device inventory. No ports, cloud lookups or elevated privileges."""
from __future__ import annotations

import concurrent.futures
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import tempfile
import threading
import time

INTERVAL = 300
MAX_DEVICES = 512
MAX_EVENTS = 60
RETENTION = 30 * 86400
PRIVATE = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
ICONS = ("device", "router", "phone", "computer", "printer", "camera", "tv", "plug")
MAC = re.compile(r"(?:[0-9a-f]{2}:){5}[0-9a-f]{2}")
LABELS = {"online": "Online", "missing": "Neodpovedá", "unknown": "Neoverené"}


def ip_json(*args):
    return json.loads(subprocess.check_output(["ip", "-j", "-4", *args], timeout=4, text=True))


def local_scope(routes, addresses):
    """Only one physical-interface default route, on a bounded directly attached private subnet."""
    if not routes:
        raise ValueError("Nie je dostupná lokálna sieť")
    routes = sorted(routes, key=lambda r: int(r.get("metric",0)))
    if len(routes)>1 and int(routes[0].get("metric",0))==int(routes[1].get("metric",0)):
        raise ValueError("Nejednoznačná lokálna sieť")
    route = routes[0]
    interface = route.get("dev", "")
    if not re.fullmatch(r"(?:eth|en|wlan|wl)[a-zA-Z0-9_.-]*", interface):
        raise ValueError("Nie je dostupná domáca LAN/Wi-Fi")
    gateway = ipaddress.IPv4Address(route["gateway"])
    for iface in addresses:
        if iface.get("ifname") != interface:
            continue
        for item in iface.get("addr_info", []):
            if item.get("family") != "inet" or item.get("scope") != "global":
                continue
            host = ipaddress.IPv4Interface(f'{item["local"]}/{item["prefixlen"]}')
            net = host.network
            if (24 <= net.prefixlen <= 30 and gateway in net and gateway != host.ip
                    and any(net.subnet_of(p) for p in PRIVATE)
                    and gateway not in (net.network_address, net.broadcast_address)):
                return interface, str(host.ip), str(gateway), net
    raise ValueError("Podporovaná je priamo pripojená súkromná IPv4 sieť /24 až /30")


def get_scope():
    routes = ip_json("route", "show", "default")
    return local_scope(routes, ip_json("addr", "show"))


def neighbors(rows, scope, *, filtered=False):
    interface, _, _, net = scope
    result = {}
    for row in rows:
        try:
            ip = ipaddress.IPv4Address(row["dst"])
            mac = str(row.get("lladdr", "")).lower()
            states = row.get("state", [])
            if isinstance(states, str):
                states = [states]
            # iproute2 deliberately omits "dev" with a device-filtered dump
            # (ip/ipneigh.c, print_neigh). The caller must attest it used that filter.
            on_interface = row.get("dev") == interface or (filtered and "dev" not in row)
            if (on_interface and ip in net and MAC.fullmatch(mac)
                    and mac not in ("00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff")
                    and not set(states).intersection(("FAILED", "INCOMPLETE"))):
                result[str(ip)] = (mac, "REACHABLE" in states)
        except (ValueError, KeyError, TypeError):
            continue
    return result


def ping(interface, ip):
    # Numeric destinations only; bind to the selected local interface.
    result = subprocess.run(["ping", "-n", "-c", "1", "-W", "1", "-I", interface, ip],
                            capture_output=True, text=True, timeout=3,
                            env={**os.environ, "LC_ALL": "C"})
    if result.returncode not in (0, 1):
        raise OSError("Meranie odozvy nie je dostupné")
    match = re.search(r"time[=<]([\d.]+)\s*ms", result.stdout)
    return (result.returncode == 0, float(match[1]) if match else None)


def local_names():
    result = {}
    try:
        for line in Path("/etc/hosts").read_text(errors="replace").splitlines():
            parts = line.split("#", 1)[0].split()
            if len(parts) >= 2:
                result[parts[0]] = parts[1][:80]
    except OSError:
        pass
    return result


def vendor_table():
    """Use a locally installed IEEE database, if present; never transmit MACs."""
    for path in ("/usr/share/ieee-data/oui.txt", "/usr/share/misc/oui.txt"):
        try:
            rows = {}
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    match = re.match(r"^([0-9A-Fa-f]{2})-([0-9A-Fa-f]{2})-([0-9A-Fa-f]{2})\s+\(hex\)\s+(.+)", line)
                    if match:
                        rows["".join(match.groups()[:3]).lower()] = match[4].strip()[:100]
            if rows:
                return rows
        except OSError:
            pass
    return {}


def manufacturer(mac, vendors):
    # Locally administered/private MACs must not be assigned a manufacturer.
    return vendors.get(mac.replace(":", "")[:6], "") if mac and not int(mac[:2], 16) & 2 else ""


def scan(scope, pin, enabled, vendors):
    interface, own, gateway, net = scope
    # Verify the gateway is on-link before addressing any other host.
    if not enabled():
        raise InterruptedError
    gw_ok, gw_ms = ping(interface, gateway)
    before = neighbors(ip_json("neigh", "show", "dev", interface), scope, filtered=True)
    gm, reachable = before.get(gateway, ("", False))
    # A gateway may intentionally ignore ICMP. Its valid on-link MAC is
    # enough to identify/pin the LAN; reachability is displayed separately.
    if not gm:
        if not enabled():
            raise InterruptedError
        gw_ok, gw_ms = ping(interface, gateway)
        before = neighbors(ip_json("neigh", "show", "dev", interface), scope, filtered=True)
        gm, reachable = before.get(gateway, ("", False))
    if not gm:
        raise ValueError("MAC adresa routera sa nepodarila zistiť")
    key = hashlib.sha256(f"{net}|{interface}|{gateway}|{gm}".encode()).hexdigest()[:24]
    if pin and pin != key:
        raise ValueError("Sieť sa zmenila; radar vypni, obnov sieť a zapni iba vo svojej sieti")
    results = {gateway: (gw_ok, gw_ms)}
    hosts = [str(ip) for ip in net.hosts() if str(ip) not in (own, gateway)]
    # At most eight simultaneous single ICMP requests; no arbitrary targets or ports.
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for i in range(0, len(hosts), 8):
            if not enabled():
                raise InterruptedError
            group = hosts[i:i+8]
            results.update(zip(group, pool.map(lambda ip: ping(interface, ip), group)))
    if not enabled() or get_scope() != scope:
        raise InterruptedError
    after = neighbors(ip_json("neigh", "show", "dev", interface), scope, filtered=True)
    if after.get(gateway, ("", False))[0] != gm:
        raise ValueError("Router sa počas merania zmenil")
    names = local_names()
    try:
        own_mac=Path("/sys/class/net",interface,"address").read_text().strip().lower()
        if not MAC.fullmatch(own_mac):own_mac=""
    except OSError:
        own_mac=""
    output = [dict(ip=own, mac=own_mac, hostname=socket.gethostname()[:80], vendor=manufacturer(own_mac,vendors), icon="computer", ms=None)]
    for ip, (ok, ms) in results.items():
        mac, fresh = after.get(ip, ("", False))
        confirmed = ok or fresh or (ip == gateway and reachable)
        if not confirmed and ip != gateway:
            continue
        output.append(dict(ip=ip, mac=mac, hostname=names.get(ip, ""), vendor=manufacturer(mac, vendors),
                           icon="router" if ip == gateway else "device", ms=ms, confirmed=confirmed))
    return key, str(net), gateway, output


class Inventory:
    def __init__(self):
        self.lock = threading.RLock()
        self.wake = threading.Event()
        self.path = None
        self.enabled = False
        self.epoch = 0
        self.pin = ""
        self.network = ""
        self.gateway = ""
        self.rows = {}
        self.at = 0
        self.status = "Radar je vypnutý"
        self.busy = False
        self.last_request = 0

    def attach(self, path, enabled):
        with self.lock:
            self.path = Path(path)
            try:
                if self.path.is_symlink() or self.path.stat().st_size > 4_000_000:
                    raise ValueError
                data = json.loads(self.path.read_text())
                self.pin = str(data["pin"])[:24]
                self.network = str(data["network"])[:32]
                self.gateway = str(data["gateway"])[:15]
                self.rows = {k:v for k,v in data["rows"].items() if isinstance(v, dict) and
                             re.fullmatch(r"[a-f0-9]{24}", k) and {"ip","mac","hostname","vendor","icon","ms","name","first","last","state","misses","new","events"} <= v.keys()}
                if len(self.rows)>MAX_DEVICES:
                    raise ValueError
                for r in self.rows.values():
                    ipaddress.IPv4Address(r["ip"])
                    if (not all(isinstance(r[k],str) for k in ("mac","hostname","vendor","icon","name"))
                            or r["icon"] not in ICONS or len(r["name"])>48
                            or type(r["new"]) is not bool
                            or not all(type(r[k]) in (int,float) and 0<=r[k]<time.time()+60 for k in ("first","last"))
                            or not isinstance(r["events"],list) or len(r["events"])>MAX_EVENTS
                            or any(not isinstance(e,list) or len(e)!=2 or type(e[0]) not in (int,float)
                                   or not 0<=e[0]<time.time()+60 or e[1] not in ("online","missing") for e in r["events"])):
                        raise ValueError
                    r["state"] = "unknown"
                    r["misses"] = 0
                    r["ms"] = None
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                self.pin, self.network, self.gateway, self.rows = "", "", "", {}
            self.enabled = enabled is True
            self.status = "Čakám na prvé meranie" if self.enabled else "Radar je vypnutý"

    def _save(self):
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".lan-", dir=self.path.parent)
        try:
            with os.fdopen(fd, "w") as f:
                json.dump(dict(pin=self.pin,network=self.network,gateway=self.gateway,rows=self.rows), f, ensure_ascii=False)
            os.replace(tmp, self.path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def toggle(self, enabled):
        with self.lock:
            if self.path is None:
                raise ValueError
            if enabled == self.enabled:
                return
            self.epoch += 1
            self.enabled = enabled
            self.at = 0
            self.status = "Čakám na meranie" if enabled else "Radar je vypnutý"
            # Retain saved labels/history on normal re-enable; only reset the network
            # identity if the user explicitly confirms a different network.
            self.wake.set()

    def reset_network(self):
        with self.lock:
            if self.enabled:
                raise ValueError
            self.pin = self.network = self.gateway = ""
            self.rows = {}
            self._save()

    def request(self):
        with self.lock:
            if not self.enabled or self.busy or time.monotonic()-self.last_request<60:
                return False
            self.last_request = time.monotonic()
            self.wake.set()
            return True

    def valid(self, epoch):
        with self.lock:
            return self.enabled and self.epoch == epoch

    @staticmethod
    def _event(row, now, status):
        row["events"] = [[t,s] for t,s in row["events"] if t>=now-RETENTION][-MAX_EVENTS+1:] + [[now,status]]

    def apply(self, key, network, gateway, devices, now=None):
        now = time.time() if now is None else now
        with self.lock:
            if self.pin and self.pin != key:
                raise ValueError("Iná sieť")
            baseline = not self.pin
            self.pin,self.network,self.gateway = key,network,gateway
            seen = set()
            full = False
            # MAC identity persists across DHCP address changes. Unknown MACs are
            # tied to IP only and never inherit a known device's label.
            for dev in devices:
                ident = hashlib.sha256(("mac:"+dev["mac"] if dev["mac"] else "ip:"+dev["ip"]).encode()).hexdigest()[:24]
                seen.add(ident)
                if dev["mac"]:
                    ip_only=hashlib.sha256(("ip:"+dev["ip"]).encode()).hexdigest()[:24]
                    if ip_only in self.rows and not self.rows[ip_only]["name"]:
                        # A stronger identity replaces an unlabeled IP-only observation.
                        old=self.rows.pop(ip_only)
                        if ident not in self.rows:
                            old.update(mac=dev["mac"],icon=dev["icon"])
                            self.rows[ident]=old
                confirmed = dev.get("confirmed", True)
                row = self.rows.get(ident)
                if row is None:
                    if len(self.rows)>=MAX_DEVICES:
                        full = True
                        continue
                    row = dict(**{k:v for k,v in dev.items() if k!="confirmed"},name="",first=now,last=now if confirmed else 0,
                               state="online" if confirmed else "unknown",misses=0,
                               new=not baseline,events=[[now,"online"]] if confirmed else [])
                    self.rows[ident] = row
                else:
                    row.update(ip=dev["ip"],mac=dev["mac"],hostname=dev["hostname"],vendor=dev["vendor"])
                    if confirmed:
                        if not row["events"] or row["events"][-1][1]!="online":
                            self._event(row,now,"online")
                        row.update(ms=dev["ms"],last=now,state="online",misses=0)
                    else:
                        row.update(ms=None,state="unknown")
            for ident,row in list(self.rows.items()):
                if ident in seen:
                    continue
                row["misses"] += 1
                row["ms"] = None
                if row["misses"] >= 3 and row["state"] != "missing":
                    row["state"] = "missing"
                    self._event(row,now,"missing")
                elif row["misses"] < 3:
                    row["state"] = "unknown"
            self.at = now
            self.status = f"Limit {MAX_DEVICES} uložených zariadení; ďalšie neuložené" if full else "Meranie dokončené"
            self._save()

    def edit(self, ident, name, icon):
        with self.lock:
            if not isinstance(ident,str) or ident not in self.rows or not isinstance(name,str) or len(name)>48 or (name and not name.isprintable()) or icon not in ICONS:
                raise ValueError
            self.rows[ident].update(name=name.strip(),icon=icon,new=False)
            self._save()

    def acknowledge(self):
        with self.lock:
            for row in self.rows.values():
                row["new"] = False
            self._save()

    def summary(self):
        with self.lock:
            return dict(enabled=self.enabled,at=self.at,new=sum(r["new"] for r in self.rows.values()))

    def snapshot(self, *, include_events=True):
        with self.lock:
            stale = not self.enabled or not self.at or time.time()-self.at>INTERVAL*2+90 or self.status.startswith("Chyba")
            rows = []
            for ident,r in self.rows.items():
                row = dict(r,id=ident,events=[e for e in r["events"] if e[0]>=time.time()-RETENTION][-MAX_EVENTS:] if include_events else [])
                if stale:
                    row.update(state="unknown",ms=None)
                rows.append(row)
            rows.sort(key=lambda r:(not r["new"],r["state"]!="online",r["icon"]!="router",r["name"] or r["hostname"] or r["ip"]))
            return dict(enabled=self.enabled,available=self.path is not None,at=self.at,status=self.status,
                        busy=self.busy,network=self.network,gateway=self.gateway,devices=rows,
                        online=sum(r["state"]=="online" for r in rows),
                        missing=sum(r["state"]=="missing" for r in rows),
                        unknown=sum(r["state"]=="unknown" for r in rows),new=sum(r["new"] for r in rows))


def run(state):
    inv = state.lan
    vendors = vendor_table()
    while not state.stop_event.is_set():
        inv.wake.clear()
        with inv.lock:
            enabled,epoch,pin = inv.enabled,inv.epoch,inv.pin
            inv.busy = enabled
            if enabled:
                inv.last_request = time.monotonic()
                inv.status = "Hľadám zariadenia v lokálnej sieti…"
        if enabled:
            try:
                scope = get_scope()
                result = scan(scope,pin,lambda:inv.valid(epoch) and not state.stop_event.is_set(),vendors)
                with inv.lock:
                    if inv.valid(epoch):
                        inv.apply(*result)
            except InterruptedError:
                pass
            except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as e:
                with inv.lock:
                    if inv.valid(epoch):
                        inv.status = "Chyba: "+(str(e) if isinstance(e,ValueError) else "Meranie nie je dostupné")[:130]
                        inv.at = 0
            finally:
                with inv.lock:
                    inv.busy = False
        inv.wake.wait(INTERVAL if enabled else 30)
