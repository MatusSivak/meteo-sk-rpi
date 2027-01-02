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
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

LOCAL = ZoneInfo("Europe/Bratislava")
BRENT_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"
GOLD_URL = "https://api.gold-api.com/price/XAU"
GOLD_HISTORY_URL = "https://alyawmgold.com/api/v1/history?metal=XAU&interval=daily&limit=365"
HISTORY_SOURCES = {
    "brent": ("EIA / FRED", "https://fred.stlouisfed.org/series/DCOILBRENTEU", "Denný spot"),
    "gold": ("AlyawmGold", "https://alyawmgold.com/", "Denný priemer spotu (Gold API)"),
}
HISTORY_DAYS = (30, 90, 365)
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


def parse_brent_history(payload, today=None):
    today = today or datetime.now(timezone.utc).date()
    records = {}
    reader = csv.DictReader(io.StringIO(payload))
    if "DCOILBRENTEU" not in (reader.fieldnames or ()):
        raise ValueError("Unexpected Brent feed")
    for row in reader:
        try:
            d = date.fromisoformat(row.get("observation_date") or row["DATE"])
            price = _positive(row["DCOILBRENTEU"])
        except (ValueError, KeyError, TypeError):
            continue  # Non-trading days have blank or "." observations.
        if today-timedelta(days=365) <= d <= today:
            records[d.isoformat()] = price
    if not records:
        raise ValueError("No Brent observation")
    return [Quote(price,day) for day,price in sorted(records.items())]


def parse_brent(payload,today=None):
    return parse_brent_history(payload,today)[-1]


def parse_gold_history(data,today=None):
    """Daily reference averages; omit computed fallback values and market closures."""
    today=today or datetime.now(timezone.utc).date()
    if (not isinstance(data,dict) or data.get("symbol")!="XAU" or data.get("currency")!="USD"
        or data.get("unit")!="troy_ounce" or data.get("interval")!="daily"
        or data.get("priceType")!="historical_spot_reference" or not isinstance(data.get("data"),list)):
        raise ValueError("Unexpected historical gold feed")
    records={}
    for row in data["data"]:
        try:
            if row.get("isCalculatedFallback") is not False or row.get("isMarketClosed") is not False:
                continue
            d=date.fromisoformat(row["date"])
            price=_positive(row["average"])
        except (AttributeError,TypeError,KeyError,ValueError):
            continue
        if today-timedelta(days=365) <= d < today:
            records[d.isoformat()]=price
    if not records:
        raise ValueError("No real gold observation")
    return [Quote(price,day) for day,price in sorted(records.items())]


def parse_gold(data, now=None):
    now = datetime.now(timezone.utc) if now is None else now
    if not isinstance(data, dict) or data.get("symbol") != "XAU" or data.get("currency", "USD") != "USD":
        raise ValueError("Unexpected gold feed")
    stamp = datetime.fromisoformat(data["updatedAt"].replace("Z", "+00:00"))
    if stamp.tzinfo is None or stamp > now + timedelta(minutes=5) or stamp.year < 2000:
        raise ValueError("Invalid gold timestamp")
    return Quote(_positive(data["price"]), stamp.astimezone(timezone.utc).isoformat())


def fetch_brent_history():
    start = datetime.now(timezone.utc).date() - timedelta(days=365)
    query = urlencode({"id": "DCOILBRENTEU", "cosd": start.isoformat()})
    with urlopen(BRENT_URL + "?" + query, timeout=15) as response:
        return parse_brent_history(response.read(100_000).decode("utf-8-sig"))


def fetch_brent():
    return fetch_brent_history()[-1]


def fetch_gold_history():
    request=Request(GOLD_HISTORY_URL,headers={"User-Agent":"MeteoSK/1.0 (personal Raspberry Pi dashboard)","Accept":"application/json"})
    with urlopen(request,timeout=15) as response:
        return parse_gold_history(json.loads(response.read(250_000)))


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


def historical_snapshot(history,errors,demo=False,now=None):
    """One bounded chart per commodity, preserving source and observed days."""
    today=datetime.fromtimestamp(time.time() if now is None else now,timezone.utc).date()
    result={}
    for key,(source,url,label) in HISTORY_SOURCES.items():
        rows=history.get(key,[])
        points=[(q.at,q.price) for q in rows if today-timedelta(days=365)<=date.fromisoformat(q.at)<=today]
        stale=bool(errors.get(key)) or bool(points and (today-date.fromisoformat(points[-1][0])).days>7)
        status="Ukážka" if demo and points else "Staršie údaje" if stale and points else label if points else "Nedostupné" if errors.get(key) else "Načítavam…"
        result[key]=dict(points=points,source=source,source_url=url,label=label,
                         stale=stale,status=status,unit=SOURCES[key][1])
    return result


def refresh_history(state,key,fetch):
    """Separate history from spot; never replace the gold quote with a daily average."""
    try:
        rows=fetch()
        if not rows:
            raise ValueError("No history")
        with state.lock:
            old=state.market_history.get(key,[])
            if old and rows[-1].at<old[-1].at:
                raise ValueError("Older history")
            if key=="brent":
                quote=state.market_prices.get(key)
                if quote and quote.at>rows[-1].at:
                    raise ValueError("Older Brent observation")
                state.market_prices[key]=rows[-1]
                state.market_errors.pop(key,None)
            state.market_history[key]=rows
            state.market_history_errors.pop(key,None)
        delay=21600
    except (HTTPException,OSError,TypeError,KeyError,ValueError,AttributeError) as err:
        with state.lock:
            state.market_history_errors[key]=True
            if key=="brent":
                state.market_errors[key]=True
        delay=1800
        # Honour a rate-limit retry hint on the documented gold history API.
        if getattr(err,"code",None)==429:
            try:delay=max(delay,int(err.headers.get("Retry-After","0")))
            except (TypeError,ValueError,AttributeError):pass
    state.bump()
    return delay


def run_markets(state):
    due={"brent":0.0,"gold":0.0,"gold_history":0.0}
    providers={
        "brent":lambda:refresh_history(state,"brent",fetch_brent_history),
        "gold":lambda:refresh(state,"gold",fetch_gold),
        "gold_history":lambda:refresh_history(state,"gold",fetch_gold_history),
    }
    while not state.stop_event.is_set():
        for key,fetch in providers.items():
            if state.stop_event.is_set():
                return
            if time.monotonic()>=due[key]:
                due[key]=time.monotonic()+fetch()
        state.stop_event.wait(max(1,min(due.values())-time.monotonic()))
