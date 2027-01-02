"""Read ordered title and advertised technical metadata, never download or follow release links."""
from __future__ import annotations

import re
from dataclasses import replace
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


def release_quality(raw):
    # These are labels from the chart's title, not a measured stream/file.
    name = raw[:350].replace(".", " ").replace("_", " ")
    # Prefer the part after a release year / episode. A title such as
    # "Cam" or "The 4K ..." is not itself a technical label.
    marker = EPISODE.search(name,1) or YEAR.search(name,1)
    if marker:
        name=name[marker.end():]
    else:
        marker=QUALITY.search(name,1)
        if marker:
            name=name[marker.start():]
        else:
            return "", ""
    def tags(patterns):
        return " · ".join(label for label,pattern in patterns if re.search(pattern,name,re.I))
    video = tags([
        ("2160p / 4K",r"\b(?:2160p|4k|uhd)\b"),("1080p",r"\b1080p\b"),
        ("1080i",r"\b1080i\b"),("720p",r"\b720p\b"),("480p",r"\b480p\b"),
        ("WEB-DL",r"\bweb[- ]?dl\b"),("WEBRip",r"\bweb[- ]?rip\b"),("Blu-ray",r"\b(?:blu[- ]?ray|b[dr]rip|b[dr]remux|remux)\b"),
        ("DVD",r"\b(?:dvd[- ]?rip|dvd)\b"),("HDTV",r"\bhdtv\b"),
        ("CAM/TS",r"\b(?:hdcam|camrip|cam|hdts|telesync)\b"),
        ("HEVC",r"\b(?:hevc|[xh][ -]?265)\b"),("H.264",r"\b(?:avc|[xh][ -]?264)\b"),
        ("AV1",r"\bav1\b"),("HDR10+",r"\bhdr10\+"),("HDR10",r"\bhdr10(?!\+)\b"),
        ("HDR",r"\bhdr\b"),("Dolby Vision",r"\b(?:dolby[ -]?vision|dovi|dv)\b")])
    audio = tags([
        ("Dolby Atmos",r"\batmos\b"),("TrueHD",r"\btrue[ -]?hd\b"),
        ("DTS-HD MA",r"\bdts[ -]?hd[ -]?ma\b"),("DTS:X",r"\bdts[: -]x\b"),
        ("DTS-HD",r"\bdts[ -]?hd(?![ -]?ma)\b"),("DTS",r"\bdts(?![ :-]?(?:hd|x))\b"),
        ("Dolby Digital+",r"\b(?:ddp|e[ -]?ac3|dd\+)"),("Dolby Digital",r"\b(?:ac3|dd)(?![+p])\b"),
        ("AAC",r"\baac\b"),("FLAC",r"\bflac\b"),("Opus",r"\bopus\b"),
        ("7.1",r"(?<!\d)7[ .]1(?!\d)"),("5.1",r"(?<!\d)5[ .]1(?!\d)"),
        ("2.0",r"(?<!\d)2[ .]0(?!\d)")])
    return video,audio


def release_metadata(item):
    return dict(seeders=item.seeders,leechers=item.leechers,video=item.video_quality,audio=item.audio_quality)


class ChartParser(HTMLParser):
    """Use only the category and text of title links. Do not follow any links."""

    def __init__(self):
        super().__init__()
        self.in_table = False
        self.category = None
        self.in_title = False
        self.title = ""
        self.cells = []
        self.in_cell = False
        self.groups = ([], [])
        self.seen = (set(), set())

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self.in_table = dict(attrs).get("id") == "searchResult"
        elif self.in_table and tag == "tr":
            self.category, self.title = None, ""
            self.cells, self.in_cell = [], False
        elif self.in_table and tag == "td":
            self.cells.append("")
            self.in_cell = True
        elif self.in_table and tag == "a":
            href = dict(attrs).get("href") or ""
            category = re.search(r"/browse/(2\d\d)\b", href)
            if category:
                self.category = int(category[1])
            self.in_title = "/torrent/" in href

    def handle_data(self, data):
        if self.in_title:
            self.title += data[:350 - len(self.title)]
        if self.in_cell and self.cells:
            self.cells[-1] += data[:256-len(self.cells[-1])]

    def handle_endtag(self, tag):
        if tag == "a":
            self.in_title = False
        elif tag == "td":
            self.in_cell = False
        elif tag == "table":
            self.in_table = False
        elif self.in_table and tag == "tr" and self.category in MOVIES | SERIES:
            tab = int(self.category in SERIES)
            item = clean_title(self.title, bool(tab))
            # The existing chart schema ends with separate SE and LE columns.
            # Missing/non-numeric cells remain unknown rather than being zero.
            def count(value):
                value=value.strip()
                return int(value) if re.fullmatch(r"[0-9]{1,9}",value) else None
            se,le = (count(self.cells[-2]),count(self.cells[-1])) if len(self.cells)>=5 else (None,None)
            video,audio = release_quality(self.title)
            item = replace(item,seeders=se,leechers=le,video_quality=video,audio_quality=audio)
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
