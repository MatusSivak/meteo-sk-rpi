"""Read only the ordered title metadata from the site's 48-hour video chart."""
from __future__ import annotations

import re
import time
from html.parser import HTMLParser
from http.client import HTTPException
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from ..config import MediaConfig
from ..constants import VIEW_MEDIA
from ..state import AppState, MediaTitle

MOVIES = {201, 202, 207, 209, 210, 211}
SERIES = {205, 208, 212}
MAX_BYTES = 2_000_000
MAX_AGE = 7200
EPISODE = re.compile(r"\b(?:s\d{1,3}(?:\s*e\d{1,4})?|\d{1,2}x\d{2,3}|season\s+\d+)\b", re.I)
YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
QUALITY = re.compile(r"\b(?:480[pi]|720[pi]|1080[pi]|2160[pi]|4k|uhd|web(?:[- ]?(?:dl|rip))?|"
                     r"bluray|blu-ray|b[dr]rip|dvdrip|hdtv|x26[45]|hevc|hdrip|complete)\b", re.I)


def clean_title(raw: str, series: bool) -> MediaTitle:
    name = " ".join(raw[:350].replace(".", " ").replace("_", " ").split())
    # Remove uploader prefixes and technical tags only after a title has started.
    name = re.sub(r"^\[[^]]{1,32}\]\s*", "", name)
    ep = EPISODE.search(name, 1) if series else None
    quality = QUALITY.search(name, 1)
    end = min((m.start() for m in (ep, quality) if m), default=len(name))
    year = YEAR.search(name, 1, end)
    if year:
        end = year.start()
    title = name[:end].strip(" -:([|")
    detail = ep.group().upper().replace(" ", "") if ep else year.group() if year else ""
    return MediaTitle(title, detail)


class ChartParser(HTMLParser):
    """Use only the category and text of title links. Do not follow any links."""

    def __init__(self):
        super().__init__()
        self.in_table = False
        self.category = None
        self.in_title = False
        self.title = ""
        self.groups = ([], [])
        self.seen = (set(), set())

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.in_table = dict(attrs).get("id") == "searchResult"
        elif self.in_table and tag == "tr":
            self.category, self.title = None, ""
        elif self.in_table and tag == "a":
            href = dict(attrs).get("href") or ""
            category = re.search(r"/browse/(2\d\d)\b", href)
            if category:
                self.category = int(category[1])
            self.in_title = "/torrent/" in href

    def handle_data(self, data):
        if self.in_title:
            self.title += data[:350 - len(self.title)]

    def handle_endtag(self, tag):
        if tag == "a":
            self.in_title = False
        elif tag == "table":
            self.in_table = False
        elif self.in_table and tag == "tr" and self.category in MOVIES | SERIES:
            tab = int(self.category in SERIES)
            item = clean_title(self.title, bool(tab))
            key = re.sub(r"[\W_]", "", item.title.casefold())
            if not key or len(self.groups[tab]) >= 10:
                return
            identity = (key, "" if tab else item.detail)
            if identity not in self.seen[tab]:
                self.seen[tab].add(identity)
                self.groups[tab].append(item)


def fetch_chart(base_url: str):
    if not isinstance(base_url, str) or urlsplit(base_url).scheme != "https":
        raise ValueError("Invalid media URL")
    request = Request(base_url.rstrip("/") + "/top/48h200", headers={"Accept": "text/html"})
    with urlopen(request, timeout=12) as response:
        if urlsplit(response.geturl()).path.rstrip("/") != "/top/48h200":
            raise ValueError("Redirected away from the 48-hour chart")
        data = response.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ValueError("Oversized chart")
    parser = ChartParser()
    parser.feed(data.decode("utf-8", errors="replace"))
    parser.close()
    if parser.in_table or not any(parser.groups):
        raise ValueError("Missing video chart")
    return parser.groups


def refresh_media(cfg: MediaConfig, state: AppState) -> bool:
    try:
        groups = fetch_chart(cfg.base_url)
    except (OSError, ValueError, HTTPException, AssertionError):
        with state.lock:
            if time.time() - state.media_updated >= MAX_AGE:
                state.media = ([], [])
                state.media_updated = 0
            state.media_status = "Obnova zlyhala" if state.media_updated else "Zdroj je nedostupný"
            state.generation += 1
        return False

    with state.lock:
        state.media = groups
        if not state.media_weekly and len(groups[state.media_tab]) <= 5:
            state.media_page = 0
        state.media_updated = time.time()
        state.media_status = ""
        if state.view_id == VIEW_MEDIA:
            state.generation += 1
    return True


def run_media(cfg: MediaConfig, state: AppState, path) -> None:
    from .cinema import remember_chart
    while not state.stop_event.is_set():
        state.force_media.clear()
        ok = refresh_media(cfg, state)
        if ok:
            remember_chart(path, state)
        state.force_media.wait(60 * cfg.interval_minutes if ok else 300)
