"""Optional local HTTPS administration. Only explicitly listed settings are writable."""

import asyncio
import datetime as dt
import getpass
import hashlib
import io
import ipaddress
import json
import logging
import os
from pathlib import Path
import secrets
import socket
import ssl
import tempfile
import threading
import time

from aiohttp import web
from .config import load_config
from .constants import DEFAULT_ORDER, VIEW_NAMES

NETWORKS = tuple(map(ipaddress.ip_network, ["127.0.0.0/8", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]))
LIMITS = {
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
FLAGS = ("display.auto_night_dim", "display.start_auto_cycle", "media.enabled", "internet.enabled")
KEYS = ("traffic.tomtom_key", "media.tmdb_key", "spotify.client_id", "spotify.client_secret", "spotify.refresh_token")
COOKIE = "__Host-meteo"


def local(addr):
    try:
        ip = ipaddress.ip_address(addr)
        return any(ip in net for net in NETWORKS)
    except ValueError:
        return False


def write_private(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".meteo-private-", delete=False) as f:
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
            os.replace(f.name, path)
        finally:
            Path(f.name).unlink(missing_ok=True)


def merge(path, updates):
    raw = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    for field, value in updates.items():
        section, name = field.split(".")
        raw.setdefault(section, {})[name] = value
    write_private(path, json.dumps(raw, indent=2, ensure_ascii=False).encode() + b"\n")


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
    merge(path, {"admin.enabled": True})
    print(f"https://{host}:{load_config(path).admin.port}/")
    print("Odtlačok certifikátu SHA-256", cert.fingerprint(hashes.SHA256()).hex(":"))
    print("Po reštarte aplikácie porovnaj odtlačok pred prihlásením.")


def settings(path):
    cfg = load_config(path)

    def value(key):
        section, name = key.split(".")
        return getattr(getattr(cfg, section), name)

    return dict(
        values={k: value(k) for k in [*LIMITS, *FLAGS, "display.views"]},
        configured=[k for k in KEYS if value(k)],
        limits=LIMITS,
        names=VIEW_NAMES,
        order=DEFAULT_ORDER,
    )


def validate(data):
    for k, v in data.items():
        if k in LIMITS and type(v) is int and LIMITS[k][0] <= v <= LIMITS[k][1]:
            continue
        if k in FLAGS and type(v) is bool:
            continue
        if k in KEYS and isinstance(v, str) and 0 < len(v.strip()) <= 4096 and v.isprintable():
            continue
        if (
            k == "display.views"
            and isinstance(v, list)
            and v
            and all(type(i) is int and i in DEFAULT_ORDER for i in v)
            and len(set(v)) == len(v)
        ):
            continue
        raise ValueError
    if data.get("display.start_view") not in data.get("display.views", []):
        raise ValueError


def status(state):
    with state.lock:
        return dict(
            view="Menu" if state.launcher_open else VIEW_NAMES[state.view_id],
            brightness=state.brightness_pct,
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


def application(path, state):
    stored = (path.parent / ".meteo-admin" / "password").read_bytes()
    if len(stored) != 48:
        raise ValueError("Invalid password file")
    sessions = {}
    attempts = []

    @web.middleware
    async def guard(req, handler):
        if not local(req.remote):
            raise web.HTTPForbidden()
        if req.method == "POST":
            if (
                req.headers.get("X-Meteo") != "1"
                or req.content_type != "application/json"
                or req.headers.get("Origin") != "https://" + req.host
            ):
                raise web.HTTPForbidden()
        if (
            req.path not in ("/", "/api/login")
            and sessions.get(req.cookies.get(COOKIE), 0) <= time.monotonic()
        ):
            raise web.HTTPUnauthorized()
        response = await handler(req)
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Frame-Options": "DENY",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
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

    @routes.get("/")
    async def index(req):
        return web.Response(
            body=Path(__file__).with_name("admin.html").read_bytes(),
            content_type="text/html",
            charset="utf-8",
        )

    @routes.post("/api/login")
    async def login(req):
        password = (await body(req)).get("password")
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
        res = web.json_response({})
        res.set_cookie(COOKIE, token, secure=True, httponly=True, samesite="Strict", max_age=3600, path="/")
        return res

    @routes.post("/api/logout")
    async def logout(req):
        sessions.pop(req.cookies.get(COOKIE), None)
        res = web.json_response({})
        res.set_cookie(COOKIE, "", max_age=0, secure=True, httponly=True, samesite="Strict", path="/")
        return res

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
        merge(path, {**data,"display.menu_version":2})
        return web.json_response(settings(path))

    @routes.get("/api/status")
    async def overview(req):
        return web.json_response(status(state))

    @routes.get("/api/screen.jpg")
    async def screen(req):
        frame = state.screen
        if frame is None:
            raise web.HTTPServiceUnavailable()
        buffer = io.BytesIO()
        frame.convert("RGB").save(buffer, "JPEG", quality=90)
        return web.Response(body=buffer.getvalue(), content_type="image/jpeg")

    @routes.post("/api/restart")
    async def restart(req):
        asyncio.get_running_loop().call_later(0.5, state.restart.set)
        return web.json_response({})

    app.add_routes(routes)
    return app


def start(path, cfg, state):
    def serve():
        try:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(path.parent / ".meteo-admin" / "tls.pem")
            web.run_app(
                application(path, state),
                host="0.0.0.0",
                port=int(cfg.admin.port),
                ssl_context=context,
                handle_signals=False,
                access_log=None,
                print=None,
            )
        except (OSError, ValueError):
            logging.exception("Správa sa nespustila. Skontroluj port a --setup-admin.")

    threading.Thread(target=serve, name="admin", daemon=True).start()
