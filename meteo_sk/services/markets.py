"""Public commodity price observation feeds, independent of the weekly fuel feed.

Brent is the latest published daily Europe spot (EIA via FRED), not a live
futures contract. Gold API provides XAU/USD spot per troy ounce without a key.
Quotation times, rather than poll times, are always kept.
"""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from http.client import HTTPException
import io
import json
import math
import time
from urllib.parse import urlencode
from urllib.request import urlopen
from zoneinfo import ZoneInfo

LOCAL = ZoneInfo("Europe/Bratislava")
BRENT_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
GOLD_URL = "https://api.gold-api.com/price/XAU"
SOURCES = {
    # Label, USD unit, credit, source page, polling interval, maximum quote age.
    "brent": ("Ropa Brent", "USD/barel", "EIA / FRED", "https://fred.stlouisfed.org/series/DCOILBRENTEU", 21600, 7*86400),
    "gold": ("Zlato", "USD/tr. oz", "Gold API", "https://gold-api.com/assets/gold", 900, 3*86400),
}


@dataclass(frozen=True)
class Quote:
    price: float
    # Brent has a date only; for XAU this is a UTC timestamp.
    at: str


def _positive(value):
    if isinstance(value, bool):
        raise ValueError("Invalid price")
    p = float(value)
    if not math.isfinite(p) or p <= 0:
        raise ValueError("Invalid price")
    return p


def parse_brent(payload, today=None):
    today = today or datetime.now(timezone.utc).date()
    latest = None
    reader = csv.DictReader(io.StringIO(payload))
    if "DCOILBRENTEU" not in (reader.fieldnames or ()):
        raise ValueError("Unexpected Brent feed")
    for row in reader:
        try:
            d = date.fromisoformat(row.get("observation_date") or row["DATE"])
            price = _positive(row["DCOILBRENTEU"])
        except (ValueError, KeyError, TypeError):
            continue  # Non-trading days have blank or "." observations.
        if d <= today and (latest is None or d.isoformat() > latest.at):
            latest = Quote(price, d.isoformat())
    if latest is None:
        raise ValueError("No Brent observation")
    return latest


def parse_gold(data, now=None):
    now = datetime.now(timezone.utc) if now is None else now
    if not isinstance(data, dict) or data.get("symbol") != "XAU" or data.get("currency", "USD") != "USD":
        raise ValueError("Unexpected gold feed")
    stamp = datetime.fromisoformat(data["updatedAt"].replace("Z", "+00:00"))
    if stamp.tzinfo is None or stamp > now + timedelta(minutes=5) or stamp.year < 2000:
        raise ValueError("Invalid gold timestamp")
    return Quote(_positive(data["price"]), stamp.astimezone(timezone.utc).isoformat())


def fetch_brent():
    start = datetime.now(timezone.utc).date() - timedelta(days=30)
    query = urlencode({"id": "DCOILBRENTEU", "cosd": start.isoformat()})
    with urlopen(BRENT_URL + "?" + query, timeout=15) as response:
        return parse_brent(response.read(100_000).decode("utf-8-sig"))


def fetch_gold():
    with urlopen(GOLD_URL, timeout=12) as response:
        return parse_gold(json.loads(response.read(32_000)))


def snapshot(prices, errors, demo=False, now=None):
    """Pure rendering DTO for both UI entry points."""
    now = time.time() if now is None else now
    current = datetime.fromtimestamp(now, timezone.utc)
    result = []
    for key, (name, unit, source, url, _, max_age) in SOURCES.items():
        quote = prices.get(key)
        stamp = ""
        status = "Nedostupné" if errors.get(key) else "Načítavam…"
        stale = False
        if quote is not None:
            if key == "brent":
                observed = date.fromisoformat(quote.at)
                age = (current.date() - observed).days * 86400
                stamp = observed.strftime("%d.%m.%Y")
            else:
                observed = datetime.fromisoformat(quote.at)
                age = now - observed.timestamp()
                stamp = observed.astimezone(LOCAL).strftime("%d.%m.%Y %H:%M")
            stale = bool(errors.get(key)) or age > max_age
            status = "Staršie údaje" if stale else "Denný spot" if key == "brent" else "Spot"
            if demo:
                status, stale = "Ukážka", False
        result.append(dict(id=key, name=name, unit=unit, source=source, source_url=url,
                           value=quote.price if quote is not None else None, stamp=stamp,
                           status=status, stale=stale, unavailable=quote is None))
    return result


def refresh(state, key, fetch):
    """One source failure must not discard its previous quote or the other source."""
    try:
        quote = fetch()
        with state.lock:
            old = state.market_prices.get(key)
            if old and quote.at < old.at:
                raise ValueError("Older observation")
            state.market_prices[key] = quote
            state.market_errors.pop(key, None)
        delay = SOURCES[key][4]
    except (HTTPException, OSError, TypeError, KeyError, ValueError, AttributeError):
        with state.lock:
            state.market_errors[key] = True
        delay = 900
    state.bump()
    return delay


def run_markets(state):
    due = {"brent": 0.0, "gold": 0.0}
    providers = {"brent": fetch_brent, "gold": fetch_gold}
    while not state.stop_event.is_set():
        for key, fetch in providers.items():
            if state.stop_event.is_set():
                return
            if time.monotonic() >= due[key]:
                due[key] = time.monotonic() + refresh(state, key, fetch)
        state.stop_event.wait(max(1, min(due.values()) - time.monotonic()))
