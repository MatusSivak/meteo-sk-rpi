"""Revocable browser remember-me credentials, bound to the current admin password.

Only an HMAC of each randomly generated token is persisted. Keep the existing
scoped Android display credentials and short API sessions separate.
"""
import hashlib
import hmac
import json
import math
import secrets
import time

from .config import write_private
from .display_session import TOKEN, DIGEST

TTL = 90 * 86400
MAX_SESSIONS = 32


class BrowserSessions:
    def __init__(self, path, password_record):
        self.path = path.parent / ".meteo-admin" / "browser-sessions.json"
        self.key = hashlib.sha256(password_record + b"meteo-browser-session-v1").digest()
        self.sessions = self._load()

    def _digest(self, token):
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            return None
        return hmac.new(self.key, token.encode("ascii"), hashlib.sha256).hexdigest()

    def _load(self):
        try:
            if self.path.stat().st_size > 8192:
                return {}
            data = json.loads(self.path.read_text())
            if not isinstance(data, dict) or len(data) > MAX_SESSIONS:
                return {}
            # Pi can boot before NTP adjusts the clock; retain the bounded
            # records and check expiry against the clock at each request.
            return {k: v for k, v in data.items() if DIGEST.fullmatch(k)
                    and type(v) in (int, float) and math.isfinite(v) and v > 0}
        except (OSError, ValueError, TypeError, OverflowError):
            return {}

    def _save(self, sessions):
        write_private(self.path, json.dumps(sessions, allow_nan=False).encode("ascii"))
        self.sessions = sessions

    def issue(self, token=None):
        now = time.time()
        token = token or secrets.token_urlsafe(32)
        fingerprint = self._digest(token)
        if fingerprint is None:
            raise ValueError("Invalid browser credential")
        current = {k: v for k, v in self.sessions.items() if v > now and k != fingerprint}
        current = dict(sorted(current.items(), key=lambda p: p[1], reverse=True)[:MAX_SESSIONS - 1])
        current[fingerprint] = now + TTL
        self._save(current)
        return token

    def valid(self, token):
        key = self._digest(token)
        now = time.time()
        return key is not None and now < self.sessions.get(key, 0)

    def revoke(self, token):
        key = self._digest(token)
        if key in self.sessions:
            self._save({k: v for k, v in self.sessions.items() if k != key})
