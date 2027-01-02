"""Waste collection calendar (Hamuliakovo live iCal + verified 2026/2027 offline fallback)."""

from __future__ import annotations

import datetime
import time
import urllib.request
from zoneinfo import ZoneInfo

from ..constants import MAX_WASTE
from ..state import AppState, WasteData, WasteEvent

USER_AGENT = "MeteoSK-RPi/8.0"
YARD_SOURCE = "https://www.obechamuliakovo.sk/24277/obecny-zberny-dvor"
LOCAL_YARD_TIME = ZoneInfo("Europe/Bratislava")


def yard_hours(at: datetime.datetime | None = None) -> dict:
    """Regular municipal opening hours; temporary changes are announced separately.

    Source: municipal collection-yard page (updated 2026-02-25, checked
    2027-01-02), with winter hours also confirmed by its 2026-10-28 notice.
    The official switch follows Slovak clock changes, not calendar months.
    """
    local = datetime.datetime.now(LOCAL_YARD_TIME) if at is None else (
        at.replace(tzinfo=LOCAL_YARD_TIME) if at.tzinfo is None else at.astimezone(LOCAL_YARD_TIME))
    summer = bool(local.dst())
    return dict(season="Letný" if summer else "Zimný", days="Streda a sobota",
                morning="08:00–12:00", afternoon="13:00–18:00" if summer else "13:00–16:00",
                source=YARD_SOURCE, checked="2027-01-02")


def _date_to_daynum(d: datetime.date) -> int:
    return (d - datetime.date(1970, 1, 1)).days


def _daynum_to_date(dn: int) -> datetime.date:
    return datetime.date(1970, 1, 1) + datetime.timedelta(days=dn)


def _insert_event(events: list[WasteEvent], day_num: int, kind: int, from_live: bool) -> None:
    for ev in events:
        if ev.kind == kind:
            if ev.day_num == day_num:
                if from_live:
                    ev.from_live = True
                return
            if not from_live and ev.from_live and abs(ev.day_num - day_num) <= 3:
                return

    dt = _daynum_to_date(day_num)
    events.append(
        WasteEvent(
            day_num=day_num,
            kind=kind,
            day=dt.day,
            month=dt.month,
            year=dt.year,
            py_wday=dt.weekday(),
            from_live=from_live,
        )
    )
    events.sort(key=lambda e: (e.day_num, e.kind))
    del events[MAX_WASTE:]


def _fill_hamuliakovo_fallback(events: list[WasteEvent], today_num: int, zko_28d: bool) -> None:
    base_zko = _date_to_daynum(datetime.date(2026, 1, 5))     # Monday ZKO 14/28d
    base_plast = _date_to_daynum(datetime.date(2026, 1, 26))  # Monday Plasty/Trojzber (every 4w)
    base_papier = _date_to_daynum(datetime.date(2026, 1, 12)) # Monday Papier (every 8w)
    base_bio = _date_to_daynum(datetime.date(2026, 1, 16))    # Friday BIO

    zko_step = 28 if zko_28d else 14
    for dn in range(today_num, today_num + 68):
        dt = _daynum_to_date(dn)
        wday = dt.weekday()  # 0=Mon, 4=Fri
        if wday == 0:
            if (dn - base_zko) % zko_step == 0:
                _insert_event(events, dn, 0, False)
            if (dn - base_plast) % 28 == 0:
                _insert_event(events, dn, 1, False)
            if (dn - base_papier) % 56 == 0:
                _insert_event(events, dn, 2, False)
        elif wday == 4:
            bio_step = 14 if 3 <= dt.month <= 11 else 28
            if (dn - base_bio) % bio_step == 0:
                _insert_event(events, dn, 3, False)


def _classify_summary(summary: str, ev_day: int, today_num: int, zko_28d: bool, events: list[WasteEvent]) -> None:
    if ev_day < today_num or not summary:
        return
    s = summary.lower()
    if "zko" in s or "komun" in s:
        if zko_28d and "14" in s and "28" not in s:
            return
        _insert_event(events, ev_day, 0, True)
    elif "tried" in s or "plast" in s or "trojzber" in s:
        _insert_event(events, ev_day, 1, True)
    elif "papier" in s:
        _insert_event(events, ev_day, 2, True)
    elif "bio" in s:
        _insert_event(events, ev_day, 3, True)
    elif "sklo" in s:
        _insert_event(events, ev_day, 4, True)


def _parse_ical(text: str, today_num: int, zko_28d: bool, events: list[WasteEvent]) -> bool:
    if "BEGIN:VCALENDAR" not in text:
        return False
    # Unfold RFC5545 folded lines
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    in_ev = False
    ev_day = 0
    summary = ""
    for line in lines:
        if line.startswith("BEGIN:VEVENT"):
            in_ev = True
            ev_day = 0
            summary = ""
        elif line.startswith("END:VEVENT"):
            if in_ev and ev_day > 0 and summary:
                _classify_summary(summary, ev_day, today_num, zko_28d, events)
            in_ev = False
        elif in_ev and line.startswith("DTSTART"):
            if ":" in line:
                val = line.split(":", 1)[1].strip()
                if len(val) >= 8 and val[:8].isdigit():
                    try:
                        dt = datetime.date(int(val[0:4]), int(val[4:6]), int(val[6:8]))
                        ev_day = _date_to_daynum(dt)
                    except Exception:
                        pass
        elif in_ev and line.startswith("SUMMARY:"):
            summary = line[8:].strip()
    return True


def rebuild_waste_offline(state: AppState) -> None:
    today_num = _date_to_daynum(datetime.date.today())
    with state.lock:
        zko_28d = state.waste.zko_28d
    events: list[WasteEvent] = []
    _fill_hamuliakovo_fallback(events, today_num, zko_28d)
    with state.lock:
        state.waste = WasteData(
            live_synced=False,
            zko_28d=zko_28d,
            events=events,
            updated_at=time.time(),
        )
        state.generation += 1


def refresh_waste(state: AppState) -> bool:
    today_num = _date_to_daynum(datetime.date.today())
    with state.lock:
        zko_28d = state.waste.zko_28d
        place = (state.place_name or "Hamuliakovo").strip().lower()

    events: list[WasteEvent] = []
    live_ok = False
    if place == "hamuliakovo":
        try:
            url = "https://www.obechamuliakovo.sk/kalendar/iCalFeed?category=0&ongoing=1"
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=12.0) as resp:
                ical_text = resp.read().decode("utf-8", errors="ignore")
            live_ok = _parse_ical(ical_text, today_num, zko_28d, events)
        except Exception:
            live_ok = False

    _fill_hamuliakovo_fallback(events, today_num, zko_28d)
    with state.lock:
        cur_28d = state.waste.zko_28d
        state.waste = WasteData(
            live_synced=live_ok,
            zko_28d=cur_28d,
            events=events,
            updated_at=time.time(),
        )
        state.generation += 1
    return True
