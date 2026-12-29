"""One bounded HTTPS download per interval, with a week of local history."""
from __future__ import annotations

import sqlite3
import time
import urllib.request
from http.client import HTTPException
from pathlib import Path

from ..config import InternetConfig
from ..constants import VIEW_INTERNET
from ..state import AppState, SpeedSample

URL = "https://fsn1-speed.hetzner.com/100MB.bin"
DAY = 86400


def measure(size_mib: int) -> SpeedSample:
    size = size_mib * 1024 * 1024
    request = urllib.request.Request(URL, headers={
        "Range": f"bytes=0-{size - 1}", "Accept-Encoding": "identity", "Cache-Control": "no-cache",
    })
    started = time.monotonic()
    with urllib.request.urlopen(request, timeout=10) as response:
        if response.status != 206 or not response.headers.get("Content-Range", "").startswith(f"bytes 0-{size - 1}/"):
            raise ValueError("Unexpected byte range")
        if response.headers.get("Content-Encoding", "identity") != "identity":
            raise ValueError("Compressed response")
        if not response.read(1):
            raise ValueError("No payload")
        first = time.monotonic()
        remaining = size - 1
        while remaining:
            if time.monotonic() - started > 60:
                raise TimeoutError
            chunk = response.read(min(65536, remaining))
            if not chunk:
                raise ValueError("Partial download")
            remaining -= len(chunk)
    elapsed = time.monotonic() - first
    if elapsed <= 0:
        raise ValueError("Clock unavailable")
    return SpeedSample(time.time(), (size - 1) * 8 / elapsed / 1e6, round((first - started) * 1000))


def history(path: Path, sample: SpeedSample | None = None) -> list[SpeedSample]:
    db = sqlite3.connect(path, timeout=2)
    try:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS samples (at REAL PRIMARY KEY, mbps REAL, ttfb INTEGER)")
            if sample:
                db.execute("INSERT OR REPLACE INTO samples VALUES (?,?,?)", (sample.at, sample.mbps, sample.ttfb))
            db.execute("DELETE FROM samples WHERE at < ? OR at > ?", (time.time() - 7 * DAY, time.time() + 60))
            return [SpeedSample(*row) for row in db.execute("SELECT at, mbps, ttfb FROM samples ORDER BY at")]
    finally:
        db.close()


def run_internet(cfg: InternetConfig, state: AppState, path: Path) -> None:
    try:
        samples = history(path)
    except sqlite3.Error:
        samples = []
    interval = state.internet_interval
    size = cfg.size_mib if type(cfg.size_mib) is int and 1 <= cfg.size_mib <= 64 else 16
    delay = max(0, min(interval, samples[-1].at + interval - time.time())) if samples else 0
    with state.lock:
        state.speed_samples = samples
        state.internet_status = ""
        state.generation += 1
    while not state.stop_event.is_set():
        state.measure_now.wait(delay)
        if state.stop_event.is_set():
            break
        with state.lock:
            state.measuring = True
            state.measure_now.clear()
            if state.view_id == VIEW_INTERNET:
                state.generation += 1
        start = time.monotonic()
        try:
            sample = measure(size)
        except (ValueError, OSError, HTTPException):
            sample = SpeedSample(time.time(), None, None)
        status = ""
        try:
            history(path, sample)
        except sqlite3.Error:
            status = "Chyba ukladania"
        samples = [s for s in samples if s.at >= sample.at - 7 * DAY] + [sample]
        with state.lock:
            state.speed_samples = samples
            state.internet_status = status
            state.measuring = False
            if state.view_id == VIEW_INTERNET:
                state.generation += 1
        delay = max(0, interval - (time.monotonic() - start))
