"""Spotify Web API service (OAuth2 refresh token, live playback, album cover art, full transport control)."""

from __future__ import annotations

import hashlib
import io
import json
import time
import urllib.error
import urllib.parse
import urllib.request

from PIL import Image

from ..config import LocalCache, SpotifyConfig
from ..constants import VIEW_SPOTIFY
from ..state import AppState

USER_AGENT = "MeteoSK-RPi/8.0"


class SpotifyWorker:
    def __init__(self, cfg: SpotifyConfig, cache: LocalCache, state: AppState):
        self.cfg = cfg
        self.cache = cache
        self.state = state
        self.access_token = ""
        self.token_expire_ts = 0.0
        self.refresh_token = ""

        configured = bool(cfg.client_id and cfg.client_secret and cfg.refresh_token)
        with state.lock:
            state.spotify.configured = configured
            if not configured:
                state.spotify.status = "Doplň Spotify API v config.json"
            else:
                saved_rt = cache.get("spotify_refresh_token")
                # Ignore a rotated token after editing credentials in the mobile admin.
                origin = hashlib.sha256((cfg.client_id+"\0"+cfg.refresh_token).encode()).hexdigest()
                previous = cache.get("spotify_token_origin")
                if previous != origin:
                    if previous is not None:
                        cache.delete("spotify_refresh_token")
                        saved_rt = None
                    cache.set("spotify_token_origin",origin)
                self.refresh_token = str(saved_rt) if saved_rt else cfg.refresh_token
                state.spotify.status = "Pripájam Spotify..."

    def _refresh_access_token(self) -> bool:
        if not self.state.spotify.configured:
            return False
        body = urllib.parse.urlencode(
            {
                "grant_type": "refresh_token",
                "refresh_token": self.refresh_token,
                "client_id": self.cfg.client_id,
                "client_secret": self.cfg.client_secret,
            }
        ).encode("utf-8")
        req = urllib.request.Request(
            "https://accounts.spotify.com/api/token",
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/x-www-form-urlencoded",
                "User-Agent": USER_AGENT,
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=10.0) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
            at = data.get("access_token")
            if not at:
                return False
            self.access_token = str(at)
            exp = int(data.get("expires_in") or 3600)
            self.token_expire_ts = time.monotonic() + max(300, exp - 120)
            new_rt = data.get("refresh_token")
            if new_rt and new_rt != self.refresh_token:
                self.refresh_token = str(new_rt)
                self.cache.set("spotify_refresh_token", self.refresh_token)
            with self.state.lock:
                self.state.spotify.has_token = True
            return True
        except Exception:
            return False

    def _ensure_token(self) -> bool:
        if self.access_token and time.monotonic() < self.token_expire_ts:
            return True
        return self._refresh_access_token()

    def _fetch_cover(self, url: str) -> Image.Image | None:
        if not url:
            return None
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=8.0) as resp:
                return Image.open(io.BytesIO(resp.read())).convert("RGB")
        except Exception:
            return None

    def poll_player(self) -> bool:
        if not self.state.spotify.configured:
            return False
        for _ in range(2):
            if not self._ensure_token():
                with self.state.lock:
                    self.state.spotify.status = "Chyba Spotify tokenu"
                    self.state.generation += 1
                return False
            url = "https://api.spotify.com/v1/me/player?market=SK&additional_types=track,episode"
            req = urllib.request.Request(
                url,
                headers={"Authorization": f"Bearer {self.access_token}", "User-Agent": USER_AGENT},
            )
            try:
                with urllib.request.urlopen(req, timeout=10.0) as resp:
                    if resp.status == 204:
                        with self.state.lock:
                            self.state.spotify.active = False
                            self.state.spotify.playing = False
                            self.state.spotify.status = "Spotify nehrá"
                            self.state.generation += 1
                        return True
                    data = json.loads(resp.read().decode("utf-8", errors="replace"))
            except urllib.error.HTTPError as e:
                if e.code == 401:
                    self.access_token = ""
                    continue
                with self.state.lock:
                    self.state.spotify.status = f"Spotify HTTP {e.code}"
                    self.state.generation += 1
                return False
            except Exception:
                with self.state.lock:
                    self.state.spotify.status = "Chyba siete"
                    self.state.generation += 1
                return False

            dev = data.get("device") or {}
            item = data.get("item") or {}
            track = str(item.get("name") or "")
            artists = item.get("artists") or []
            artist = ", ".join(str(a.get("name") or "") for a in artists[:2] if isinstance(a, dict))
            if not artist and isinstance(item.get("show"), dict):
                artist = str(item["show"].get("name") or "")
            album_obj = item.get("album") or item.get("show") or {}
            album = str(album_obj.get("name") or "")
            imgs = album_obj.get("images") or []
            # Pick ~300px image if available (lightweight for RPi)
            cover_url = ""
            if imgs:
                cover_url = str(imgs[1]["url"] if len(imgs) > 1 else imgs[0]["url"])

            cover_img = None
            need_cover = bool(cover_url and cover_url != self.state.spotify.cover_url)
            if need_cover:
                cover_img = self._fetch_cover(cover_url)

            with self.state.lock:
                sp = self.state.spotify
                sp.active = bool(track or dev.get("name"))
                sp.playing = bool(data.get("is_playing", False))
                sp.shuffle = bool(data.get("shuffle_state", False))
                vol = dev.get("volume_percent")
                if isinstance(vol, (int, float)):
                    sp.volume = max(0, min(100, int(vol)))
                sp.progress_ms = int(data.get("progress_ms") or 0)
                sp.duration_ms = int(item.get("duration_ms") or 0)
                sp.sync_ts = time.monotonic()
                sp.track = track or "Bez názvu"
                sp.artist = artist
                sp.album = album
                sp.device = str(dev.get("name") or "Spotify")
                if need_cover:
                    sp.cover_url = cover_url
                    sp.cover_img = cover_img
                elif not cover_url:
                    sp.cover_url = ""
                    sp.cover_img = None
                sp.status = "OK"
                self.state.generation += 1
            return True
        return False

    def _send_cmd(self, cmd: str, vol: int, shuffle: bool) -> bool:
        mapping = {
            "play": ("PUT", "https://api.spotify.com/v1/me/player/play"),
            "pause": ("PUT", "https://api.spotify.com/v1/me/player/pause"),
            "next": ("POST", "https://api.spotify.com/v1/me/player/next"),
            "prev": ("POST", "https://api.spotify.com/v1/me/player/previous"),
            "volume": ("PUT", f"https://api.spotify.com/v1/me/player/volume?volume_percent={max(0, min(100, vol))}"),
            "shuffle": ("PUT", f"https://api.spotify.com/v1/me/player/shuffle?state={'true' if shuffle else 'false'}"),
        }
        if cmd not in mapping:
            return False
        method, url = mapping[cmd]
        for _ in range(2):
            if not self._ensure_token():
                return False
            req = urllib.request.Request(
                url,
                data=b"",
                method=method,
                headers={
                    "Authorization": f"Bearer {self.access_token}",
                    "Content-Length": "0",
                    "User-Agent": USER_AGENT,
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=8.0) as resp:
                    return 200 <= resp.status < 300
            except urllib.error.HTTPError as e:
                if e.code == 401:
                    self.access_token = ""
                    continue
                if e.code == 403:
                    with self.state.lock:
                        self.state.spotify.status = "Vyžaduje Spotify Premium"
                        self.state.generation += 1
                elif e.code == 404:
                    with self.state.lock:
                        self.state.spotify.status = "Zapni Spotify aplikáciu"
                        self.state.generation += 1
                return False
            except Exception:
                return False
        return False

    def _process_pending(self) -> None:
        with self.state.lock:
            cmd = self.state.spotify.pending_cmd
            vol = self.state.spotify.target_vol
            shf = self.state.spotify.target_shuffle
            self.state.spotify.pending_cmd = ""
        if not cmd:
            return
        ok = self._send_cmd(cmd, vol, shf)
        with self.state.lock:
            if ok:
                if cmd == "play":
                    self.state.spotify.playing = True
                elif cmd == "pause":
                    self.state.spotify.playing = False
                elif cmd == "volume":
                    self.state.spotify.volume = vol
                elif cmd == "shuffle":
                    self.state.spotify.shuffle = shf
            self.state.generation += 1
        if ok:
            time.sleep(0.22)
            self.poll_player()

    def run_forever(self) -> None:
        next_poll = 0.0
        while not self.state.stop_event.is_set():
            if not self.state.spotify.configured:
                self.state.stop_event.wait(2.0)
                continue

            if self.state.spotify_cmd_event.is_set():
                self.state.spotify_cmd_event.clear()
                self._process_pending()
                next_poll = time.monotonic() + 4.0
                continue

            on_view = (self.state.view_id == VIEW_SPOTIFY and not self.state.launcher_open)
            if on_view and (self.state.force_spotify_refresh.is_set() or time.monotonic() >= next_poll):
                self.state.force_spotify_refresh.clear()
                ok = self.poll_player()
                interval = 4.0 if (ok and self.state.spotify.playing) else 9.0
                next_poll = time.monotonic() + interval

            self.state.spotify_cmd_event.wait(timeout=0.25)
