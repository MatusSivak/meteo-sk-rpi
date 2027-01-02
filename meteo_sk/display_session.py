"""One revocable, scoped Android display credential; no administrator password stored."""
import hashlib
import hmac
import json
import re
import secrets
import time

from .config import write_private

TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
DIGEST = re.compile(r"[0-9a-f]{64}")
TTL = 90 * 86400
TOUCH_INTERVAL = 86400


class DisplaySession:
    def __init__(self, path, password_record):
        self.path = path.parent / ".meteo-admin" / "display-session.json"
        self.key = hashlib.sha256(password_record + b"meteo-display-session-v1").digest()

    def _digest(self, token):
        return hmac.new(self.key, token.encode("ascii"), hashlib.sha256).hexdigest()

    def _load(self):
        try:
            if self.path.stat().st_size > 512:
                return None
            value = json.loads(self.path.read_text())
            if (not isinstance(value, dict) or not DIGEST.fullmatch(str(value.get("digest", "")))
                    or type(value.get("seen")) not in (int, float)
                    or not 0 <= time.time() - value["seen"] < TTL):
                return None
            return value
        except (OSError, ValueError, TypeError):
            return None

    def _save(self, value):
        write_private(self.path, json.dumps(value, allow_nan=False).encode("ascii"))

    def issue(self):
        token = secrets.token_urlsafe(32)
        self._save({"digest": self._digest(token), "seen": time.time()})
        return token

    def valid(self, token):
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            return False
        value = self._load()
        if not value or not hmac.compare_digest(self._digest(token), value["digest"]):
            return False
        if time.time() - value["seen"] >= TOUCH_INTERVAL:
            try:
                self._save({"digest": value["digest"], "seen": time.time()})
            except OSError:
                pass  # Existing credential still valid; retry on next use.
        return True

    def paired(self):
        return self._load() is not None

    def revoke(self):
        self.path.unlink(missing_ok=True)


def display_route(method, path):
    """Allow only the dashboard, its media and its existing visible actions.
    This credential cannot read settings, secrets, or run updates/restarts."""
    if method == "GET":
        return (path in ("/portal", "/portal.js", "/api/portal")
                or re.fullmatch(r"/api/portal/[0-9]{1,2}(?:/(?:image|detail|tmdb-logo|ihrysko-cover))?", path)
                or re.fullmatch(r"/api/comics/[a-f0-9]{20}", path)
                or re.fullmatch(r"/api/flight-photo/[a-f0-9]{20}", path)
                or re.fullmatch(r"/api/timelapse/[a-f0-9]{32}/(?:poster|clip)", path))
    if method == "POST":
        return path == "/api/logout" or re.fullmatch(r"/api/portal/[0-9]{1,2}", path)
    return False
