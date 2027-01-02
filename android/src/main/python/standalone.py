"""Private in-process data backend for the standalone Android dashboard.

No listener, Pi connection, remote admin session or HTTP server is started.
The Android activity calls this module directly. Reuse the production
providers and data/rendering models, with Android-safe worker selection.
"""
from __future__ import annotations

import base64
import hashlib
import ipaddress
import json
import os
import re
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit, parse_qs

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
os.environ.setdefault("OMP_NUM_THREADS", "1")

import certifi
os.environ.setdefault("SSL_CERT_FILE", certifi.where())

from aiohttp import web
from meteo_sk import constants as c, portal
from meteo_sk.config import load_config, merge, LocalCache
from meteo_sk.state import AppState
from meteo_sk.services.frame import PhotoFrame
from meteo_sk.services.scheduler import ServiceScheduler
from meteo_sk.services import (
    weather, waste, lightning, notifications, commute, tonight, local_info,
    orbit, fuel, comics, chess_puzzle, boardgames, cinema, weekly, timelapse,
    connectivity, internet,
)

_session = None
_lifecycle = threading.RLock()

# Native settings fields are explicitly whitelisted; paths, user-provided
# binaries, server settings and the installation location cannot be imported.
_FIELDS = (
    ("Poloha", (
        ("location.place", "Obec", "text"), ("location.district", "Okres", "text"),
        ("location.lat", "Zemepisná šírka (0 = automaticky)", "number"),
        ("location.lon", "Zemepisná dĺžka (0 = automaticky)", "number"),
    )),
    ("Kamera a 3D tlačiareň", (
        ("camera.ip", "IP kamery (prázdne = vypnuté)", "text"),
        ("camera.port", "HTTP port kamery", "int"),
        ("camera.user", "Používateľ kamery", "text"),
        ("camera.password", "Heslo kamery", "secret"),
        ("camera.channel", "Kanál kamery", "int"),
        ("printer_camera.stream_url", "Priamy HTTP(S) JPEG/MJPEG zdroj", "text"),
        ("printer_camera.printer_ip", "IP 3D tlačiarne", "text"),
        ("printer_camera.printer_port", "Port tlačiarne (0 = auto)", "int"),
    )),
    ("Tapo", (
        ("tapo.email", "Tapo e-mail", "text"),
        ("tapo.password", "Tapo heslo", "secret"),
        ("tapo.plug_ips", "IP zásuviek (oddelené čiarkou)", "list"),
    )),
    ("Filmy a stolové hry", (
        ("media.tmdb_key", "TMDB API kľúč", "secret"),
        ("boardgames.token", "BoardGameGeek API token", "secret"),
        ("boardgames.bestsellers", "Bestsellers: BGG odkazy/ID", "text"),
    )),
    ("Spotify", (
        ("spotify.client_id", "Client ID", "text"),
        ("spotify.client_secret", "Client secret", "secret"),
        ("spotify.refresh_token", "Refresh token", "secret"),
    )),
    ("Kalendár a doprava", (
        ("calendar.ical_urls", "Súkromné HTTPS iCal URL (čiarky)", "list"),
        ("traffic.tomtom_key", "TomTom API kľúč", "secret"),
        ("traffic.arrival", "Čas príchodu", "text"),
    )),
    ("Ostatné", (
        ("internet.enabled", "Meranie internetu", "bool"),
        ("waste.zko_28d", "Odvoz odpadu každých 28 dní", "bool"),
    )),
)

def _private_ip(value):
    if not value:
        return
    ip = ipaddress.IPv4Address(value)
    if not any(ip in ipaddress.ip_network(x) for x in ("10.0.0.0/8","172.16.0.0/12","192.168.0.0/16")):
        raise ValueError("IP musí byť v domácej sieti")

def _validate(key, kind, value):
    if kind == "bool":
        if type(value) is not bool: raise ValueError("Neplatná voľba")
    elif kind == "int":
        value = int(value)
        if not 0 <= value <= 65535: raise ValueError("Neplatný port alebo kanál")
    elif kind == "number":
        value = float(value)
        if not -180 <= value <= 180: raise ValueError("Neplatná súradnica")
    elif kind == "list":
        if not isinstance(value, list) or len(value)>25: raise ValueError("Neplatný zoznam")
        if any(not isinstance(v,str) or len(v)>3000 for v in value): raise ValueError("Neplatný zoznam")
        value=[v.strip() for v in value if v.strip()]
    elif not isinstance(value,str) or len(value)>10000 or "\x00" in value:
        raise ValueError("Neplatný text")
    if key in ("camera.ip","printer_camera.printer_ip"): _private_ip(value)
    if key=="tapo.plug_ips":
        for v in value: _private_ip(v)
    if key=="printer_camera.stream_url" and value:
        u=urlsplit(value)
        if u.scheme not in ("http","https") or not u.hostname: raise ValueError("Použi priamy HTTP(S) JPEG/MJPEG zdroj; RTSP vyžaduje iný prehrávač")
        _private_ip(u.hostname)
    if key=="calendar.ical_urls":
        for v in value:
            if urlsplit(v).scheme!="https": raise ValueError("Kalendár musí používať HTTPS")
    if key=="boardgames.bestsellers": boardgames.imports(value)
    return value

class AndroidScheduler(ServiceScheduler):
    def start(self):
        cfg,s=self.cfg,self.state
        s.commute=cfg.traffic
        weather.init_location(cfg.location,s)
        s.waste.zko_28d=cfg.waste.zko_28d
        s.calendar.configured=bool(cfg.calendar.ical_urls)
        waste.rebuild_waste_offline(s)
        root=Path(cfg.cache_path).parent
        s.sokoban.attach(root/".sokoban-daily.json")
        # Android does not expose the Pi's iproute2/ARP table or ffmpeg.
        s.lan.attach(root/".lan-android.json",False)
        s.timelapse.attach(root/".timelapse",bool(cfg.printer_camera.timelapse_enabled and cfg.printer_camera.stream_url))
        workers=[
            ("weather",self._meteo_loop),
            ("lightning",lambda:lightning.run_lightning(s)),
            ("notifications",lambda:notifications.run_notifications(s)),
            ("traffic",lambda:commute.run_traffic(cfg.traffic,s,root/".tomtom-usage.json")),
            ("tonight",lambda:tonight.run_tonight(cfg.media,s)),
            ("releases",lambda:local_info.run_releases(s)),
            ("orbit",lambda:orbit.run_orbit(cfg.orbit,s)),
            ("fuel",lambda:fuel.run_fuel(s)),
            ("flights",self._flight_loop),
            ("flight-routes",self._flight_route_loop),
            ("comics",lambda:comics.run(s,root/".comic-notices.json")),
            ("chess",lambda:chess_puzzle.run(s,root/".chess-daily.json")),
            ("bgg",lambda:boardgames.run(cfg.boardgames,s)),
            ("weekly",lambda:weekly.run(cfg.media,s)),
            ("details",lambda:cinema.run_details(cfg.media,s)),
        ]
        # Credentials and device targets are never copied from Pi or guessed.
        if cfg.camera.ip and cfg.camera.password:
            workers.append(("camera",self.camera_worker.run_forever))
        if cfg.printer_camera.stream_url:
            workers.extend([("printer-camera",self.printer_camera_worker.run_forever),
                            ("timelapse",lambda:timelapse.run(s,s.timelapse)),
                            ("encoder",lambda:timelapse.run_encoder(s,s.timelapse))])
        if cfg.printer_camera.printer_ip:
            workers.append(("printer",self.printer_telemetry_worker.run_forever))
        if cfg.tapo.email and cfg.tapo.password and cfg.tapo.plug_ips:
            workers.append(("tapo",self.tapo_worker.run_forever))
        if cfg.spotify.refresh_token and cfg.spotify.client_id and cfg.spotify.client_secret:
            workers.append(("spotify",self.spotify_worker.run_forever))
        if cfg.internet.enabled:
            s.internet_enabled=True
            s.upload_enabled=bool(cfg.internet.upload_mib)
            s.internet_interval=60*cfg.internet.interval_minutes
            path=root/".internet.sqlite3"
            workers.extend([("connectivity",lambda:connectivity.run_connectivity(s,path)),
                            ("internet",lambda:internet.run_internet(cfg.internet,s,path))])
        for name,target in workers:
            t=threading.Thread(target=target,name=name,daemon=True)
            t.start(); self._threads.append(t)

class LocalDashboard:
    def __init__(self, path, start_workers=True):
        self.root=Path(path).resolve(); self.root.mkdir(parents=True,exist_ok=True)
        self.path=self.root/"settings.json"
        if not self.path.exists():
            merge(self.path,{"camera.ip":"","printer_camera.stream_url":"","printer_camera.printer_ip":"",
                             "internet.enabled":False,"media.enabled":False,"admin.enabled":False})
        self.cfg=load_config(self.path)
        self.cfg.cache_path=str(self.root/".cache.json")
        self.cfg.admin.enabled=False
        self.order=[v for v in c.DEFAULT_ORDER if v not in (c.VIEW_TV,c.VIEW_PARKING,c.VIEW_HASHI,c.VIEW_NONOGRAM)]
        self.cfg.display.views=list(self.order)
        self.state=AppState(start_view=c.VIEW_HOME)
        self.state.frame=PhotoFrame(self.root)
        self.scheduler=AndroidScheduler(self.cfg,LocalCache(self.cfg.cache_path),self.state)
        self.state.commute=self.cfg.traffic
        weather.init_location(self.cfg.location,self.state)
        self.state.sokoban.attach(self.root/".sokoban-daily.json")
        self.state.lan.attach(self.root/".lan-android.json",False)
        if start_workers:self.scheduler.start()

    def close(self):
        self.scheduler.stop()

    def settings(self):
        groups=[]
        for title,fields in _FIELDS:
            group=[]
            for key,label,kind in fields:
                section,name=key.split(".")
                value=getattr(getattr(self.cfg,section),name)
                group.append(dict(key=key,label=label,kind=kind,value=value))
            groups.append(dict(title=title,fields=group))
        return json.dumps(groups,ensure_ascii=False)

    def update(self,raw):
        values=json.loads(raw)
        allowed={k:kind for _,group in _FIELDS for k,_,kind in group}
        if not isinstance(values,dict) or not set(values)<=set(allowed):raise ValueError("Neplatné nastavenia")
        change={k:_validate(k,allowed[k],v) for k,v in values.items()}
        if "boardgames.bestsellers" in change:change["boardgames.imported_at"]=time.time()
        merge(self.path,change)

    def menu(self):
        return dict(pages=c.app_pages(self.order),names=c.VIEW_NAMES[:c.VIEW_TV],place=self.state.place_name,
                    favorites=c.favorite_views(self.order,self.cfg.display.favorites),standalone=True)

    def page(self,view,hours):
        s=self.state
        if view not in self.order and view!=c.VIEW_CLOCK:raise web.HTTPNotFound()
        with s.lock:
            s.view_id=view
            portal.watch(s,view)
            page=portal.overview(s,view,self.order,hours)
        if view==c.VIEW_CAMERA and not self.cfg.camera.ip:page["localHint"]="Nastav priamu IP kameru (Nastavenia aplikácie)."
        if view==c.VIEW_PRINTER_CAM and not self.cfg.printer_camera.stream_url:page["localHint"]="Nastav priamy JPEG/MJPEG zdroj. Pi/go2rtc nie je potrebný, no kamera musí poskytovať vlastný HTTP stream."
        if view==c.VIEW_TAPO and not self.cfg.tapo.plug_ips:page["localHint"]="Nastav IP adresy zásuviek a Tapo účet."
        if view==c.VIEW_LAN:page["localLanNotice"]="Android zisťuje odpoveď IP, nie MAC. Názvy nastav ručne; zmena DHCP môže zmeniť identitu IP."
        if view==c.VIEW_MEDIA and not self.cfg.media.tmdb_key:page["localHint"]="Zadaj vlastný TMDB API kľúč v nastaveniach aplikácie."
        if view==c.VIEW_TIMELAPSE and not self.cfg.printer_camera.stream_url:
            page["localHint"]="Časozber vyžaduje vlastný obrazový zdroj a telemetriu tlačiarne."
            page["timelapse"]["available"]=False
        return page

    def request(self,method,rawpath,body=""):
        """Return {status, mime, body} directly to Java. No socket server."""
        s=self.state
        if len(rawpath)>1024 or not rawpath.startswith("/") or rawpath.startswith("//"):
            return response(400)
        url=urlsplit(rawpath)
        q={k:v[-1] for k,v in parse_qs(url.query).items()}
        p=url.path
        try:
            if method=="GET" and p=="/api/portal": return json_response(self.menu())
            if method=="POST":
                m=re.fullmatch(r"/api/portal/(\d{1,2})",p)
                if not m: return response(403)
                view=int(m[1]); data=json.loads(body)
                if view not in self.order or not isinstance(data,dict):return response(400)
                if view==c.VIEW_LAN and data.get("action")=="enable":
                    if type(data.get("enabled")) is not bool:return response(400)
                    s.lan.toggle(data["enabled"])
                    return json_response({})
                with s.lock:
                    if view==c.VIEW_TIMELAPSE and data.get("action")=="recording":
                        enabled=data.get("enabled")
                        if type(enabled) is not bool or not self.cfg.printer_camera.stream_url:return response(400)
                        merge(self.path,{"printer_camera.timelapse_enabled":enabled})
                        s.timelapse.toggle(enabled)
                    else:portal.command(s,view,data)
                return json_response({})
            if method!="GET":return response(403)
            m=re.fullmatch(r"/api/portal/(\d{1,2})(?:/(image|detail|tmdb-logo))?",p)
            if m:
                view=int(m[1]); kind=m[2]
                if not (view in self.order or view==c.VIEW_CLOCK):return response(404)
                if kind is None:
                    hours=int(q.get("hours",24))
                    if hours not in (1,6,24,168,720):return response(400)
                    return json_response(self.page(view,hours))
                if kind=="tmdb-logo" and view==c.VIEW_MEDIA:
                    return response(200,(Path(portal.__file__).parent/"assets"/"tmdb-logo.png").read_bytes(),"image/png")
                if kind=="image":
                    idx=int(q.get("index",0)); hd=int(q.get("hd",1))
                    if not 0<=idx<=9999999999 or hd not in (1,2,3):return response(400)
                    raw=s.frame.jpeg(idx) if view==c.VIEW_FRAME else portal.picture(s,view,idx,q.get("lightning")!="0",hd)
                    return response(200,raw,"image/jpeg")
                if kind=="detail" and view==c.VIEW_MEDIA:
                    series=int(q.get("series","-1"));idx=int(q.get("index","-1"))
                    if series not in (0,1) or idx<0:return response(400)
                    with s.lock:
                        if q.get("period")=="week":
                            ident=int(q.get("id","-1"))
                            item=next((x for x in s.weekly_titles[series] if x.tmdb_id==ident),None)
                        else:
                            group=s.media[series];item=group[idx] if idx<len(group) else None
                    if item is None:return response(404)
                    info=cinema.lookup(item,series==1,self.cfg.media.tmdb_key,int(time.time()/3600))
                    result={k:info.get(k) for k in ("title","year","runtime","genres","desc","providers","source","rating","trailer","imdb_url")}
                    if info.get("cover"):result["cover"]=base64.b64encode(portal.jpeg(info["cover"])).decode()
                    return json_response(result)
            m=re.fullmatch(r"/api/comics/([a-f0-9]{20})",p)
            if m:
                pic=s.comics.get(m[1]);return response(200,pic[0],pic[1]) if pic else response(404)
            m=re.fullmatch(r"/api/photos/(\d{1,10})",p)
            if m:return response(200,s.frame.jpeg(int(m[1]),thumbnail=True),"image/jpeg")
            m=re.fullmatch(r"/api/timelapse/([a-f0-9]{32})/(poster|clip)",p)
            if m:
                f=s.timelapse.media(m[1],m[2])
                return dict(status=200,mime={".jpg":"image/jpeg",".gif":"image/gif",".mp4":"video/mp4"}.get(f.suffix,"application/octet-stream"),
                            file=str(f.resolve()),body=b"")
            return response(404)
        except web.HTTPException as e:return response(e.status)
        except (ValueError,TypeError,KeyError,IndexError,FileNotFoundError):return response(400)
        except Exception:return response(503)

def response(status,body=b"",mime="application/json"):
    return dict(status=status,mime=mime,body=body or b"{}")
def json_response(data):return response(200,portal.strict_json(data).encode("utf-8"))

def start(path):
    global _session
    with _lifecycle:
        if _session is not None and _session.root==Path(path).resolve():return
        if _session is not None:_session.close()
        _session=LocalDashboard(path)

def stop():
    global _session
    with _lifecycle:
        if _session is not None:_session.close();_session=None

def request(method,path,body=""):
    from types import SimpleNamespace
    session=_session
    return SimpleNamespace(**(session.request(method,path,body) if session else response(503)))
def settings():
    return _session.settings()
def update(raw):
    global _session
    with _lifecycle:
        session=_session
        session.update(raw)
        session.close()
        _session=LocalDashboard(session.root)

def add_photo(raw):
    return _session.state.frame.add(base64.b64decode(raw,validate=True))

def lan_enabled():
    return bool(_session and _session.state.lan.enabled)

def lan_status(message,busy=False,disable=False):
    if not _session:return
    inv=_session.state.lan
    with inv.lock:
        if disable:inv.toggle(False)
        inv.busy=bool(busy)
        inv.status=str(message)[:180]

def lan_apply(network,gateway,raw):
    if not _session:return False
    inv=_session.state.lan
    net=ipaddress.IPv4Network(network,strict=True)
    if net.prefixlen not in range(24,31):return False
    _private_ip(str(net.network_address));_private_ip(gateway)
    if ipaddress.IPv4Address(gateway) not in net:return False
    rows=[]
    for item in json.loads(raw):
        ip=item["ip"];_private_ip(ip)
        if ipaddress.IPv4Address(ip) not in net:continue
        rows.append(dict(ip=ip,mac="",hostname="",vendor="",icon="router" if ip==gateway else "device",ms=item.get("ms")))
    key=hashlib.sha256(("android-ip-only:"+network+":"+gateway).encode()).hexdigest()[:24]
    with inv.lock:
        if not inv.enabled:return False
        if inv.pin and inv.pin!=key:
            inv.busy=False;inv.status="Chyba: iná sieť. Vypni radar a obnov sieť.";return False
        inv.apply(key,network,gateway,rows)
        inv.busy=False
        inv.status="Meranie dokončené · identita podľa IP"
    return True
