"""Optional local HTTPS administration. Only explicitly listed settings are writable."""

import asyncio
from concurrent.futures import Future
import datetime as dt
import getpass
import hashlib
import io
import ipaddress
import logging
from pathlib import Path
import secrets
import socket
import ssl
import re
import html
import threading
import time

from aiohttp import web
from .hardware.touch import TouchEvent
from .config import load_config, merge, write_private, valid_time, valid_shows
from .services.tonight import search, GENRES
from .services.local_info import ERRORS
from .services.commute import LIMIT
from .services.hikvision_nas import NasClient, NasError, private_ipv4, permitted_camera
from .updates import update_status
from . import main_transition
from .display_session import DisplaySession, display_route
from .browser_session import BrowserSessions, TTL as BROWSER_TTL
from .constants import DEFAULT_ORDER, MENU_VERSION, SCREEN_H, SCREEN_W, VIEW_NAMES, VIEW_FRAME, VIEW_CLOCK, VIEW_HOME, app_pages, favorite_views
from .services.frame import MAX_UPLOAD, STORAGE_ERRORS, PhotoFrame

NETWORKS = tuple(map(ipaddress.ip_network, ["127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]))
LIMITS = {
    "traffic.buffer": (0, 60),
    "media.min_rating": (0, 9),
    "display.day_brightness": (1, 100),
    "display.night_brightness": (0, 100),
    "display.auto_cycle_sec": (5, 3600),
    "weather.interval_minutes": (5, 1440),
    "media.interval_minutes": (10, 1440),
    "internet.interval_minutes": (1, 1440),
    "internet.size_mib": (1, 64),
    "internet.upload_mib": (0, 16),
    "display.start_view": (0, len(VIEW_NAMES) - 1),
}
PREFERENCES = ("display.backend", "boardgames.bestsellers", "media.shows", "media.genre", "traffic.destination", "traffic.arrival")
FLAGS = (
    "display.dynamic_home",
    "display.start_apps",
    "traffic.plan",
    "updates.automatic",
    "display.auto_night_dim",
    "display.start_auto_cycle",
    "media.enabled",
    "internet.enabled",
    "printer_camera.timelapse_enabled",
)
KEYS = (
    "printer_camera.timelapse_stream_url",
    "boardgames.token",
    "traffic.tomtom_key",
    "media.tmdb_key",
    "spotify.client_id",
    "spotify.client_secret",
    "spotify.refresh_token",
)
COOKIE = "__Host-meteo"


def local(addr):
    try:
        ip = ipaddress.ip_address(addr)
        return any(ip in net for net in NETWORKS)
    except ValueError:
        return False


def digest(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 600000)


def setup(path):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    password = getpass.getpass("Nové heslo pre správu (12 až 256 znakov) > ")
    if not 12 <= len(password) <= 256 or password != getpass.getpass("Zopakuj heslo > "):
        raise SystemExit("Heslo je príliš krátke, príliš dlhé alebo sa nezhoduje.")
    folder = path.parent / ".meteo-admin"
    folder.mkdir(mode=0o700, exist_ok=True)
    folder.chmod(0o700)
    host = socket.gethostname().split(".")[0] + ".local"
    names = [x509.DNSName(host), x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("1.1.1.1", 53))
            addr = sock.getsockname()[0]
            if local(addr):
                names.append(x509.IPAddress(ipaddress.ip_address(addr)))
                host = addr
    except OSError:
        pass
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "Meteo SK")])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(days=1))
        .not_valid_after(now + dt.timedelta(days=365))
        .add_extension(x509.SubjectAlternativeName(names), critical=False)
        .sign(key, hashes.SHA256())
    )
    pem = serialization.Encoding.PEM
    write_private(
        folder / "tls.pem",
        cert.public_bytes(pem)
        + key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()),
    )
    salt = secrets.token_bytes(16)
    write_private(folder / "password", salt + digest(password, salt))
    (folder / "display-session.json").unlink(missing_ok=True)
    (folder / "browser-sessions.json").unlink(missing_ok=True)
    merge(path, {"admin.enabled": True})
    print(f"https://{host}:{load_config(path).admin.port}/")
    print("Odtlačok certifikátu SHA-256", cert.fingerprint(hashes.SHA256()).hex(":"))
    print("Po reštarte aplikácie porovnaj odtlačok pred prihlásením.")


def pairing_fingerprint(path):
    """Fingerprint of the public certificate, never the private key."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    try:
        # tls.pem contains both the public certificate and private key. Return
        # only a SHA-256 hash of the parsed public certificate.
        cert = x509.load_pem_x509_certificate((path.parent / ".meteo-admin" / "tls.pem").read_bytes())
        return cert.fingerprint(hashes.SHA256()).hex(":").upper()
    except (OSError, ValueError):
        return ""


def display_paired(path):
    try:
        stored = (path.parent / ".meteo-admin" / "password").read_bytes()
        return DisplaySession(path, stored).paired()
    except OSError:
        return False


def settings(path):
    cfg = load_config(path)

    def value(key):
        section, name = key.split(".")
        return getattr(getattr(cfg, section), name)

    return dict(
        android_pairing=pairing_fingerprint(path),
        android_display_paired=display_paired(path),
        camera_nas={"ip":cfg.camera.ip,"port":cfg.camera.port,"saved":bool(cfg.camera.user and cfg.camera.password)},
        values={k: value(k) for k in [*LIMITS, *FLAGS, *PREFERENCES, "display.views", "display.favorites"]},
        genres=GENRES,
        configured=[k for k in KEYS if value(k)],
        limits=LIMITS,
        names=VIEW_NAMES,
        order=DEFAULT_ORDER,
        clock=VIEW_CLOCK,
        pages=app_pages(cfg.display.views),
    )


def validate(data):
    for k, v in data.items():
        if k == "display.backend" and v in ("auto", "fbdev", "pygame", "headless"):
            continue
        if k == "boardgames.bestsellers":
            from .services.boardgames import imports
            imports(v)
            continue
        if k == "traffic.destination" and v in ("Bratislava", "Šamorín", "Rovinka"):
            continue
        if k == "traffic.arrival" and valid_time(v):
            continue
        if k == "media.genre" and type(v) is int and v in GENRES:
            continue
        if k == "media.shows" and valid_shows(v):
            continue
        if k in LIMITS and type(v) is int and LIMITS[k][0] <= v <= LIMITS[k][1]:
            continue
        if k in FLAGS and type(v) is bool:
            continue
        if k=="printer_camera.timelapse_stream_url":
            from urllib.parse import urlsplit
            if isinstance(v,str) and len(v)<=4096 and v.isprintable():
                u=urlsplit(v)
                if u.scheme.lower() in ("rtsp","rtsps","http","https") and u.hostname:continue
            raise ValueError
        if k in KEYS and isinstance(v, str) and 0 < len(v.strip()) <= 4096 and v.isprintable():
            continue
        if (
            k == "display.views"
            and isinstance(v, list)
            and v
            and all(type(i) is int and i in range(len(VIEW_NAMES)) for i in v)
            and len(set(v)) == len(v)
        ):
            continue
        if (k == "display.favorites" and isinstance(v, list) and len(v) <= 4
                and all(type(i) is int and i in range(len(VIEW_NAMES))
                        and i not in (VIEW_HOME, VIEW_CLOCK) for i in v)
                and len(set(v)) == len(v)):
            continue
        raise ValueError
    if data.get("display.start_view") not in data.get("display.views", []):
        raise ValueError


def status(state):
    with state.lock:
        return dict(
            view="Menu" if state.launcher_open else VIEW_NAMES[state.view_id],
            brightness=state.brightness_pct,
            usage=state.traffic_used,
            limit=LIMIT,
            traffic=state.routes_error if state.has_routing else "Odhady bez kľúča",
            services={
                "Počasie": state.forecast.valid,
                "Ovzdušie": state.air.valid,
                "Radar": bool(state.radar.frames),
                "Kalendár": state.calendar.valid,
                "Lety": state.flights.valid,
                "Tapo": any(p.online for p in state.tapo.plugs),
                "Spotify": state.spotify.has_token,
                "Kamera": state.camera.found,
                "3D tlač": state.printer_status.online,
                "Filmy": bool(state.media_updated),
                "Kiná": any(state.release_times),
                "Doprava": bool(state.roads_at or state.routes),
                "Blesky": bool(state.radar.frames and state.radar.frames[0].strikes is not None),
                "Internet": state.net_stats.get("online", False),
                "Satelity": bool(state.orbit_ready or state.orbit_data),
                "Palivá": bool(state.fuel_data),
            },
        )


def application(path, state, display=None):
    stored = (path.parent / ".meteo-admin" / "password").read_bytes()
    if len(stored) != 48:
        raise ValueError("Invalid password file")
    if state.frame.path is None:
        state.frame = PhotoFrame(path.parent)
    sessions = {}
    display_session = DisplaySession(path, stored)
    browser_sessions = BrowserSessions(path, stored)
    attempts = []

    def authenticated(token):
        return sessions.get(token, 0) > time.monotonic() or browser_sessions.valid(token)

    @web.middleware
    async def guard(req, handler):
        if not local(req.remote):
            raise web.HTTPForbidden()
        if req.method == "POST":
            # Native login is the only form-encoded endpoint. All other
            # mutations retain the JSON/custom-header CSRF protection.
            same_origin = req.headers.get("Origin") == "https://" + req.host
            if req.path == "/login":
                if not same_origin or req.content_type != "application/x-www-form-urlencoded":
                    raise web.HTTPForbidden()
            elif (not same_origin or req.headers.get("X-Meteo") != "1"
                  or req.content_type != ("image/jpeg" if req.path == "/api/photos/upload" else "application/json")):
                raise web.HTTPForbidden()
        token = req.cookies.get(COOKIE)
        if req.path not in ("/", "/api/login", "/login") and not authenticated(token):
            if display_route(req.method, req.path) and display_session.valid(token):
                req["display_session"] = True
            elif req.path == "/portal":
                raise web.HTTPFound("/?portal=1")
            else:
                raise web.HTTPUnauthorized()
        response = await handler(req)
        scripts = "'self'" if req.path in ("/portal", "/portal.js") else "'unsafe-inline'"
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Frame-Options": "DENY",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": f"default-src 'self'; img-src 'self' data: blob:; style-src 'unsafe-inline'; script-src {scripts}; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
            }
        )
        return response

    app = web.Application(middlewares=[guard], client_max_size=24576)
    routes = web.RouteTableDef()

    async def body(req):
        try:
            data = await req.json()
            if isinstance(data, dict):
                return data
        except (ValueError, TypeError):
            pass
        raise web.HTTPBadRequest()

    def admin_page(req, error="", target="/", status=200, remember=True):
        document = Path(__file__).with_name("admin.html").read_text(encoding="utf-8")
        if not authenticated(req.cookies.get(COOKIE)) or error:
            document = document.replace('autocomplete="on" hidden>', 'autocomplete="on">', 1)
        if error:
            document = document.replace('id="loginError" hidden', 'id="loginError"', 1)
            document = document.replace('<!-- LOGIN_ERROR -->', html.escape(error), 1)
            document = document.replace('id="loginReturn" value="/"',
                                        f'id="loginReturn" value="{html.escape(target, quote=True)}"', 1)
            if not remember:
                document = document.replace('name="remember" value="1" checked', 'name="remember" value="1"', 1)
        return web.Response(text=document, status=status, content_type="text/html", charset="utf-8")

    @routes.get("/")
    async def index(req):
        return admin_page(req)

    async def authenticate(password):
        now = time.monotonic()
        attempts[:] = [t for t in attempts if t > now - 60]
        if len(attempts) >= 6:
            raise web.HTTPTooManyRequests()
        attempts.append(now)
        if not isinstance(password, str) or not 12 <= len(password) <= 256:
            raise web.HTTPUnauthorized()
        value = await asyncio.to_thread(digest, password, stored[:16])
        if not secrets.compare_digest(stored[16:], value):
            raise web.HTTPUnauthorized()
        token = secrets.token_urlsafe(32)
        for old, expiry in list(sessions.items()):
            if expiry <= now:
                del sessions[old]
        sessions[token] = now + 3600
        return token

    def session_cookie(res, token, max_age=3600):
        res.set_cookie(COOKIE, token, secure=True, httponly=True, samesite="Strict", max_age=max_age, path="/")
        return res

    @routes.post("/api/login")
    async def login(req):
        data = await body(req)
        token = await authenticate(data.get("password"))
        if data.get("display") is True:
            # Successful administrator authentication permits one dedicated
            # display credential. The browser has its own remember-me setting.
            sessions.pop(token, None)
            try:
                token = display_session.issue()
            except OSError:
                raise web.HTTPServiceUnavailable()
            return session_cookie(web.json_response({"display": True}), token, max_age=90*86400)
        return session_cookie(web.json_response({}), token)

    @routes.post("/login")
    async def browser_login(req):
        """Normal form navigation lets the browser's own password manager
        recognize a successful login. No password is stored client-side by us."""
        form = await req.post()
        target = form.get("return_to", "/")
        if not isinstance(target, str) or not re.fullmatch(r"/(?:#(?:menu|nastavenia|vecer|fotky|ovladanie|nas|prechod))?|/portal(?:#[0-9]{1,2})?", target):
            raise web.HTTPBadRequest()
        remember = form.get("remember") == "1"
        # Browser login and the legacy JSON API share the exact same
        # credential verification and attempt limit.
        try:
            # This remains a single-account, password-only service. Username
            # is metadata for password managers, not an additional credential.
            token = await authenticate(form.get("password"))
        except web.HTTPUnauthorized:
            return admin_page(req, "Nesprávne heslo.", target, 401, remember)
        except web.HTTPTooManyRequests:
            return admin_page(req, "Priveľa pokusov. Počkaj minútu.", target, 429, remember)
        max_age = 3600
        if remember:
            sessions.pop(token, None)
            try:
                browser_sessions.issue(token)
            except OSError:
                raise web.HTTPServiceUnavailable()
            max_age = BROWSER_TTL
        return session_cookie(web.Response(status=303, headers={"Location":target}), token, max_age)

    @routes.post("/api/logout")
    async def logout(req):
        if req.get("display_session"):
            try:
                display_session.revoke()
            except OSError:
                raise web.HTTPServiceUnavailable()
        else:
            token = req.cookies.get(COOKIE)
            try:
                browser_sessions.revoke(token)
            except OSError:
                raise web.HTTPServiceUnavailable()
            sessions.pop(token, None)
        res = web.json_response({})
        res.set_cookie(COOKIE, "", max_age=0, secure=True, httponly=True, samesite="Strict", path="/")
        return res

    @routes.post("/api/display/revoke")
    async def revoke_display(req):
        try:
            display_session.revoke()
        except OSError:
            raise web.HTTPServiceUnavailable()
        return web.json_response({"android_display_paired": False})

    # Local, fixed-camera NAS repair. Separate from dashboard/display credentials,
    # never store passwords or accept arbitrary URLs/ISAPI operation names.
    nas_previews = {}
    nas_lock = asyncio.Lock()
    nas_attempts = []

    def nas_client(data, req):
        cfg = load_config(path).camera
        sock = req.transport.get_extra_info("sockname") if req.transport else None
        target = permitted_camera(data.get("camera_ip"),cfg.ip,sock[0] if sock else None,req.remote)
        scheme = data.get("scheme")
        if scheme not in ("http","https"):
            raise NasError("Neplatný protokol kamery.")
        saved = data.get("saved")
        if type(saved) is not bool:
            raise NasError("Zvoľ spôsob overenia kamery.")
        if saved:
            if target!=cfg.ip:
                raise NasError("Pre inú kameru zadaj jej vlastné prihlasovacie údaje.")
            if data.get("camera_user") or data.get("camera_password"):
                raise NasError("Vyber iba jeden spôsob overenia kamery.")
            user,password = cfg.user,cfg.password
        else:
            user,password = data.get("camera_user"),data.get("camera_password")
        port = cfg.port if scheme=="http" and target==cfg.ip else 443 if scheme=="https" else 80
        return NasClient(target,port,user,password,scheme)

    async def nas_handler(req, apply=False):
        if not req.secure:
            raise web.HTTPForbidden()
        if nas_lock.locked():
            return web.json_response({"error":"Prebieha iná operácia NAS."},status=409)
        async with nas_lock:
            now=time.monotonic()
            nas_attempts[:]=[t for t in nas_attempts if t > now-60]
            if len(nas_attempts)>=6:
                return web.json_response({"error":"Priveľa pokusov; počkaj minútu."},status=429)
            nas_attempts.append(now)
            data=await body(req)
            expected={"saved","camera_ip","scheme","camera_user","camera_password","new_ip"}
            if apply:expected|={"preview","nas_password"}
            if set(data)!=expected:
                raise web.HTTPBadRequest()
            # Keep only safe configuration and a short-lived, session-bound
            # preview; no camera or NAS password is cached server-side.
            for k,v in list(nas_previews.items()):
                if v[0]<=now:del nas_previews[k]
            session=req.cookies.get(COOKIE)
            try:
                new_ip=private_ipv4(data["new_ip"])
                if apply:
                    token=data.get("preview")
                    preview=nas_previews.get(token) if isinstance(token,str) else None
                    if not preview or preview[1]!=session:
                        raise NasError("Náhľad vypršal. Načítaj nový náhľad.")
                    _,_,expect_ip,expect_port,expect_scheme,expect_new,before=preview
                    if expect_new!=new_ip:
                        raise NasError("Nová adresa sa líši od náhľadu. Načítaj nový náhľad.")
                    client=nas_client(data,req)
                    if (client.ip,client.port,client.scheme)!=(expect_ip,expect_port,expect_scheme):
                        raise NasError("Adresa alebo protokol kamery sa od náhľadu zmenili.")
                    nas_password=data.get("nas_password")
                    if not isinstance(nas_password,str) or len(nas_password)>256:
                        raise NasError("Neplatné heslo NAS.")
                    # Consume the preview before any possible PUT, including
                    # error/lost-reply cases. A second write needs a fresh preview.
                    del nas_previews[token]
                    job=asyncio.create_task(asyncio.to_thread(client.apply,before,new_ip,nas_password))
                    try:
                        result=await asyncio.shield(job)
                    except asyncio.CancelledError:
                        # Keep the lock across a disconnected phone until the
                        # single in-flight write/readback actually finishes.
                        try:await job
                        except NasError:pass
                        raise
                    return web.json_response(result)
                client=nas_client(data,req)
                current=await asyncio.to_thread(client.read)
                if current.fields["ipAddress"]==new_ip:
                    return web.json_response({"current":current.preview(),"new_ip":new_ip,"unchanged":True})
                for k,v in list(nas_previews.items()):
                    if v[1]==session:del nas_previews[k]
                while len(nas_previews)>=16:del nas_previews[next(iter(nas_previews))]
                token=secrets.token_urlsafe(32)
                nas_previews[token]=(now+300,session,client.ip,client.port,client.scheme,new_ip,current.configuration)
                return web.json_response({"current":current.preview(),"new_ip":new_ip,"preview":token})
            except NasError as e:
                return web.json_response({"error":str(e)},status=400)

    @routes.post("/api/nas/preview")
    async def nas_preview(req):
        return await nas_handler(req)

    @routes.post("/api/nas/apply")
    async def nas_apply(req):
        return await nas_handler(req,True)

    @routes.get("/api/settings")
    async def read_settings(req):
        return web.json_response(settings(path))

    @routes.post("/api/settings")
    async def save(req):
        data = await body(req)
        try:
            validate(data)
        except ValueError:
            raise web.HTTPBadRequest()
        with state.lock:
            data["display.favorites"] = favorite_views(
                data["display.views"], data.get("display.favorites", load_config(path).display.favorites))
            if ("boardgames.bestsellers" in data and
                    data["boardgames.bestsellers"] != load_config(path).boardgames.bestsellers):
                data["boardgames.imported_at"] = time.time() if data["boardgames.bestsellers"].strip() else 0
            merge(path, {**data, "display.menu_version": MENU_VERSION})
            if display is not None:
                for field in ("auto_night_dim", "day_brightness", "night_brightness"):
                    key = "display." + field
                    if key in data:
                        setattr(display, field, data[key])
                state.generation += 1
        return web.json_response(settings(path))

    # Keep the existing 24 KiB JSON cap. Only this authenticated route streams JPEG data.
    upload_lock = asyncio.Lock()

    @routes.post("/api/photos/upload")
    async def upload_photo(req):
        if req.headers.get("Content-Encoding") or upload_lock.locked():
            raise web.HTTPBadRequest()
        async with upload_lock:
            raw = bytearray()
            async for chunk in req.content.iter_chunked(32768):
                raw.extend(chunk)
                if len(raw) > MAX_UPLOAD:
                    raise web.HTTPRequestEntityTooLarge(max_size=MAX_UPLOAD, actual_size=len(raw))
            try:
                ident = await asyncio.to_thread(state.frame.add, raw)
            except OverflowError:
                raise web.HTTPConflict()
            except ValueError:
                raise web.HTTPBadRequest()
            except STORAGE_ERRORS:
                raise web.HTTPServiceUnavailable()
        return web.json_response({"id": ident})

    @routes.get("/api/photos")
    async def album(req):
        result = state.frame.status()
        result["enabled"] = VIEW_FRAME in ((display and display.views) or DEFAULT_ORDER)
        result["active"] = state.view_id == VIEW_FRAME and not state.launcher_open
        return web.json_response(result)

    @routes.get("/api/photos/{ident}")
    async def preview_photo(req):
        try:
            jpeg = await asyncio.to_thread(state.frame.jpeg, int(req.match_info["ident"]), True)
        except (ValueError, *STORAGE_ERRORS):
            raise web.HTTPNotFound()
        return web.Response(body=jpeg, content_type="image/jpeg")

    @routes.post("/api/photos")
    async def control_frame(req):
        data = await body(req)
        action = data.get("action")
        if action in ("show", "play", "prev", "next") and VIEW_FRAME not in (
            (display and display.views) or DEFAULT_ORDER
        ):
            raise web.HTTPConflict()
        try:
            await asyncio.to_thread(state.frame.change, action, data)
        except ValueError:
            raise web.HTTPBadRequest()
        except STORAGE_ERRORS:
            raise web.HTTPServiceUnavailable()
        with state.lock:
            if action in ("show", "play", "prev", "next"):
                state.pending_app = VIEW_FRAME
                state.frame.controls_until = 0
            state.generation += 1
        return await album(req)

    @routes.post("/api/shows")
    async def find_shows(req):
        query = (await body(req)).get("query")
        if not isinstance(query, str) or not 2 <= len(query.strip()) <= 80:
            raise web.HTTPBadRequest()
        try:
            return web.json_response(await asyncio.to_thread(search, query.strip()))
        except ERRORS:
            raise web.HTTPBadGateway()

    @routes.post("/api/open")
    async def open_app(req):
        target = (await body(req)).get("id")
        if type(target) is not int or target not in ((display and display.views) or DEFAULT_ORDER):
            raise web.HTTPBadRequest()
        with state.lock:
            state.pending_app = target
        return web.json_response({})

    migration_task = None
    migration_message = ""

    def migration_running():
        return migration_task is not None and not migration_task.done()

    def migration_status():
        result=main_transition.available(path)
        result["busy"]=migration_running()
        if migration_message:
            result["message"]=migration_message
        if result["busy"] or state.update_restart.is_set():
            result["available"]=False
        return result

    @routes.post("/api/update")
    async def update(req):
        # Ordinary legacy branch updates stop at this one-time bridge.
        raise web.HTTPBadRequest()

    @routes.post("/api/migrate-main")
    async def migrate_main(req):
        nonlocal migration_task,migration_message
        if not req.secure:
            raise web.HTTPForbidden()
        confirmation=await body(req)
        if confirmation!={"confirm":True} or confirmation.get("confirm") is not True:
            raise web.HTTPBadRequest()
        if not migration_status()["available"] or state.restart.is_set():
            raise web.HTTPConflict()
        migration_message="Overujem schválený Main. Nechaj Pi zapnuté…"
        async def run_transition():
            nonlocal migration_message
            try:
                await asyncio.to_thread(main_transition.migrate,path,state.lock)
            except main_transition.MigrationError as exc:
                migration_message=str(exc)
            except main_transition.updates.ERRORS:
                migration_message="Kontrola alebo bezpečný prechod zlyhal. Skontroluj stav a skús znova."
            else:
                migration_message="Main pripravený. Pi sa reštartuje a overí spustenie."
                # Exit child so systemd starts the actual root Main launcher.
                state.update_restart.set()
        migration_task=asyncio.create_task(run_transition())
        return web.json_response({"started":True})

    @routes.get("/api/status")
    async def overview(req):
        return web.json_response(dict(status(state), updates=update_status(path), migration=migration_status()))

    def screen_response(after=None):
        with state.lock:
            frame = state.screen
            if frame is None:
                raise web.HTTPServiceUnavailable()
            if after == str(state.screen_id):
                return web.Response(status=204)
            headers = {"X-Frame": str(state.screen_id), "X-Controls": str(state.controls_id)}
        buffer = io.BytesIO()
        frame.convert("RGB").save(buffer, "JPEG", quality=90)
        return web.Response(body=buffer.getvalue(), content_type="image/jpeg", headers=headers)

    @routes.get("/api/screen.jpg")
    async def screen(req):
        return screen_response(req.query.get("after"))

    @routes.post("/api/touch")
    async def touch(req):
        data = await body(req)
        kind, x, y, revision = (data.get(key) for key in ("kind", "x", "y", "controls"))
        if (kind not in ("tap", "double_tap", "long_press", "swipe_left", "swipe_right", "swipe_up", "swipe_down")
                or type(x) is not int or not 0 <= x < SCREEN_W
                or type(y) is not int or not 0 <= y < SCREEN_H
                or type(revision) is not int):
            raise web.HTTPBadRequest()

        done = Future()
        with state.lock:
            if not state.screen_id or revision != state.controls_id or state.pending_touch is not None:
                raise web.HTTPConflict()
            state.pending_touch = (revision, TouchEvent(kind, x, y, ts=time.monotonic()), done)
        try:
            # Acknowledge only after the new image is visible on the physical display.
            if not await asyncio.wait_for(asyncio.wrap_future(done), timeout=3):
                raise web.HTTPConflict()
        except asyncio.TimeoutError:
            raise web.HTTPGatewayTimeout()
        finally:
            with state.lock:
                if state.pending_touch is not None and state.pending_touch[2] is done:
                    state.pending_touch = None
        return screen_response()

    @routes.post("/api/restart")
    async def restart(req):
        if migration_running() or state.update_restart.is_set():
            raise web.HTTPConflict()
        asyncio.get_running_loop().call_later(0.5, state.restart.set)
        return web.json_response({})

    from .portal import register
    register(routes, state, display, path, body)
    app.add_routes(routes)
    return app


def start(path, cfg, state):
    def serve():
        try:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(path.parent / ".meteo-admin" / "tls.pem")
            web.run_app(
                application(path, state, cfg.display),
                host="0.0.0.0",
                port=int(cfg.admin.port),
                ssl_context=context,
                handle_signals=False,
                access_log=None,
                print=lambda *_: state.admin_ready.set(),
            )
        except (OSError, ValueError):
            logging.exception("Správa sa nespustila. Skontroluj port a --setup-admin.")

    threading.Thread(target=serve, name="admin", daemon=True).start()
