"""Weekly national averages, EUR/litre, from the EU Oil Bulletin series."""

from datetime import date
import json
from urllib.request import urlopen
from http.client import HTTPException

URL = "https://www.fuel-prices.eu/_ci/cache/history_SK.json"


def prices():
    with urlopen(URL, timeout=12) as response:
        data = json.loads(response.read(750_000))
    if not isinstance(data, dict) or data.get("is_monthly"):
        raise ValueError
    dates, petrol, diesel = data["d"], data["p"], data["g"]
    if len(dates) != len(petrol) or len(petrol) != len(diesel):
        raise ValueError
    rows = [(date.fromisoformat(d), float(p), float(g)) for d, p, g in zip(dates, petrol, diesel) if p and g]
    rows = sorted(r for r in rows if 0 < r[1] < 10 and 0 < r[2] < 10 and r[0] <= date.today())
    if len(rows) < 2:
        raise ValueError
    return rows[-52:]


def run_fuel(state):
    while not state.stop_event.is_set():
        state.force_fuel.clear()
        try:
            rows = prices()
            with state.lock:
                state.fuel_data = rows
                state.fuel_error = ""
            delay = 21600
        except (HTTPException, OSError, TypeError, KeyError, ValueError):
            with state.lock:
                state.fuel_error = "Obnova zlyhala"
            delay = 900
        state.bump()
        state.force_fuel.wait(delay)
