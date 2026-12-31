"""Outbound routes, weekday departures and a persistent TomTom request budget."""

from dataclasses import dataclass
import datetime as dt
import json
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

from ..config import write_private
from .local_info import Card, ERRORS, ROAD_URL, fetch, reports

LOCAL = ZoneInfo("Europe/Bratislava")
ORIGIN = "48.0439,17.2533"
LIMIT = 18000


@dataclass(frozen=True)
class Route:
    city: str
    end: str
    seconds: float
    metres: float
    via: str = ""
    points: tuple[str, ...] = ()

    @property
    def map_url(self):
        params = dict(api=1, origin=ORIGIN, destination=self.end, travelmode="driving")
        if self.points:
            params["waypoints"] = "|".join(self.points)
        return "https://www.google.com/maps/dir/?" + urlencode(params)


# OSRM driving routes, seconds and metres. © OpenStreetMap contributors.
BA = Route("Bratislava", "48.1486,17.1077", 1522.9, 25722.2)
LOCAL_ROAD = Route(
    "Rovinka",
    "48.0978,17.2372",
    726.2,
    7427.4,
    "Kalinkovo a Dunajská Lužná",
    ("48.059898,17.24956", "48.085934,17.257569"),
)
R7 = Route(
    "Rovinka", LOCAL_ROAD.end, 1284.2, 22371, "Šamorín a R7", ("48.030514,17.304162", "48.067371,17.261783")
)
SAMORIN = Route("Šamorín", "48.0269,17.3127", 564.1, 5990.5)
ROUTES = (BA, LOCAL_ROAD, R7, SAMORIN)


@dataclass(frozen=True)
class Trip:
    minutes: int
    delay: int | None
    km: float
    at: float | None

    @property
    def duration_label(self):
        return ("cca " if self.at is None else "") + f"{self.minutes} min"

    @property
    def details(self):
        if self.at is None:
            delay = "Odhad bez aktuálnej premávky"
        elif self.delay is None:
            delay = "Zdržanie neznáme"
        else:
            delay = f"+{self.delay} min" if self.delay else "Bez zdržania"
        return f"{self.km:.1f} km".replace(".", ",") + "  •  " + delay


def trip_for(routes, route, now):
    live = routes.get(route)
    if live and live.at is not None and 0 <= now - live.at < 1800:
        return live
    return Trip(round(route.seconds / 60), None, route.metres / 1000, None)


def snapshot(routes, now):
    trips = {r: trip_for(routes, r, now) for r in ROUTES}
    a, b = trips[LOCAL_ROAD], trips[R7]
    if a.at is None or b.at is None or abs(a.at - b.at) > 180:
        for route in (LOCAL_ROAD, R7):
            trips[route] = trip_for({}, route, now)
    return trips


def best_route(trips, city):
    return min((r for r in ROUTES if r.city == city), key=lambda r: trips[r].minutes)


def departure(cfg, trips, now):
    """Weekday plan. Only use current congestion for a near-term departure."""
    route = best_route(trips, cfg.destination)
    hour, minute = map(int, cfg.arrival.split(":"))
    arrival = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    while arrival.weekday() >= 5 or arrival < now:
        arrival += dt.timedelta(days=1)
    if arrival - now > dt.timedelta(hours=2):
        trips = snapshot({}, now.timestamp())
        route = best_route(trips, cfg.destination)
    trip = trips[route]
    leave = arrival - dt.timedelta(minutes=trip.minutes + cfg.buffer)
    day = ("Po", "Ut", "St", "Št", "Pi", "So", "Ne")[leave.weekday()]
    today = leave.date() == now.date()
    label = ("" if today else day + " ") + leave.strftime("%H:%M")
    if leave <= now:
        label = "Teraz"
    elif trip.at is None:
        label = ("cca " if today else day + " cca ") + leave.strftime("%H:%M")
    return route, trip, label


def route_card(route, trip):
    body = ("Cez " + route.via + "  •  " if route.via else "") + trip.details
    return Card("Hamuliakovo → " + route.city, body, trip.duration_label, route.map_url)


def travel(route, key):
    coords = ":".join((ORIGIN, *route.points, route.end))
    params = urlencode(
        dict(
            key=key, traffic="true", travelMode="car", routeType="fastest", routeRepresentation="summaryOnly"
        )
    )
    url = "https://api.tomtom.com/routing/1/calculateRoute/" + coords + "/json?" + params
    s = json.loads(fetch(url))["routes"][0]["summary"]
    duration, length = s["travelTimeInSeconds"], s["lengthInMeters"]
    if not all(type(v) in (int, float) and 0 < v <= 500000 for v in (duration, length)):
        raise ValueError
    delay = s.get("trafficDelayInSeconds")
    delay_min = round(delay / 60) if type(delay) in (int, float) and 0 <= delay <= duration else None
    return Trip(max(1, round(duration / 60)), delay_min, length / 1000, time.time())


def interval(now):
    if not 5 <= now.hour < 22:
        return 0
    peak = now.weekday() < 5 and (6 <= now.hour < 9 or 15 <= now.hour < 18)
    return 600 if peak else 1500


def reserve(path, now, manual):
    """Reserve a full batch before the first call, including after a restart."""
    record = json.loads(path.read_text()) if path.exists() else None
    month = now.astimezone(dt.timezone.utc).strftime("%Y-%m")
    used, last = 0, 0
    if record is not None:
        last = record["at"]
        if not isinstance(last, (int, float)) or not 0 <= last <= now.timestamp() + 300:
            raise ValueError
        if record["month"] == month:
            used = record["used"]
            if type(used) is not int or used < 0:
                raise ValueError
    period = interval(now)
    if not period or now.timestamp() - last < (300 if manual else period):
        return used, False
    if used + len(ROUTES) > LIMIT:
        return used, False
    used += len(ROUTES)
    write_private(path, json.dumps(dict(at=now.timestamp(), used=used, month=month)).encode())
    return used, True


def refresh_routes(key, state):
    results = {}
    error = ""
    for route in ROUTES:
        try:
            results[route] = travel(route, key)
        except HTTPError as exc:
            error = {401: "Skontroluj kľúč", 403: "Prístup zamietnutý", 429: "Limit TomTom"}.get(
                exc.code, "Chyba TomTom"
            )
            break
        except ERRORS:
            error = "Údaje sú neúplné"
        if state.stop_event.wait(0.35):
            return
    with state.lock:
        state.routes.update(results)
        state.routes_error = error
        state.generation += 1


def run_traffic(cfg, state, path):
    key = cfg.tomtom_key.strip() if isinstance(cfg.tomtom_key, str) else ""
    state.has_routing = bool(key)
    next_reports = 0
    first = True
    while not state.stop_event.is_set():
        manual = state.traffic_wake.is_set()
        state.traffic_wake.clear()
        if key:
            now = dt.datetime.now(LOCAL)
            try:
                used, request = reserve(path, now, manual or first)
                first = False
                state.traffic_used = used
                if request:
                    refresh_routes(key, state)
                elif used >= LIMIT:
                    state.routes_error = "Mesačný limit"
                elif not interval(now):
                    state.routes_error = "Nočná pauza do 05:00"
                elif not state.routes and not state.routes_error:
                    state.routes_error = "Čakám na obnovu"
            except ERRORS:
                state.routes_error = "Chyba počítadla"
        if manual or time.monotonic() >= next_reports:
            next_reports = time.monotonic() + 900
            try:
                rows = reports(fetch(ROAD_URL))
                with state.lock:
                    state.road_reports = rows
                    state.roads_at = time.time()
                    state.roads_error = ""
            except ERRORS:
                state.roads_error = "Obnova zlyhala"
            state.bump()
        state.traffic_wake.wait(30)
