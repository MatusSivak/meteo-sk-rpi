"""Google Calendar iCal (.ics) service with timezone & RRULE recurrence support (next 7 days)."""

from __future__ import annotations

import calendar as pycal
import datetime
import time
import urllib.request
from zoneinfo import ZoneInfo

from ..config import CalendarConfig
from ..state import AppState, CalendarEvent

USER_AGENT = "MeteoSK-RPi/8.0"

_WINDOWS_TZ_MAP = {
    "central europe standard time": "Europe/Bratislava",
    "central european standard time": "Europe/Bratislava",
    "w. europe standard time": "Europe/Berlin",
    "romance standard time": "Europe/Paris",
    "gmt standard time": "Europe/London",
    "utc": "UTC",
}

_WEEKDAY_MAP = {"MO": 0, "TU": 1, "WE": 2, "TH": 3, "FR": 4, "SA": 5, "SU": 6}


def _get_tz(tz_name: str | None, fallback_tz: ZoneInfo) -> ZoneInfo:
    if not tz_name:
        return fallback_tz
    cleaned = tz_name.strip().strip('"')
    if cleaned.lower() in _WINDOWS_TZ_MAP:
        cleaned = _WINDOWS_TZ_MAP[cleaned.lower()]
    try:
        return ZoneInfo(cleaned)
    except Exception:
        return fallback_tz


def _unescape_ical(text: str) -> str:
    return (
        text.replace("\\n", " ")
        .replace("\\N", " ")
        .replace("\\,", ",")
        .replace("\\;", ";")
        .replace("\\\\", "\\")
        .strip()
    )


def _unfold_ical(raw: str) -> list[str]:
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    out: list[str] = []
    for line in text.split("\n"):
        if (line.startswith(" ") or line.startswith("\t")) and out:
            out[-1] += line[1:]
        else:
            out.append(line)
    return out


def _parse_ical_dt(
    value: str,
    params: dict[str, str],
    local_tz: ZoneInfo,
) -> tuple[datetime.datetime | None, bool]:
    """Parse an iCal date/datetime string into timezone-aware local datetime and all_day flag."""
    val = value.strip()
    if not val:
        return None, False

    is_date = params.get("VALUE", "").upper() == "DATE" or (len(val) == 8 and val.isdigit())
    if is_date:
        digits = val[:8]
        if len(digits) != 8 or not digits.isdigit():
            return None, True
        y, m, d = int(digits[0:4]), int(digits[4:6]), int(digits[6:8])
        try:
            return datetime.datetime(y, m, d, 0, 0, 0, tzinfo=local_tz), True
        except ValueError:
            return None, True

    is_utc = val.endswith("Z")
    core = val[:-1] if is_utc else val
    if "T" not in core or len(core) < 15:
        return None, False
    try:
        y = int(core[0:4])
        m = int(core[4:6])
        d = int(core[6:8])
        hh = int(core[9:11])
        mm = int(core[11:13])
        ss = int(core[13:15])
        src_tz = ZoneInfo("UTC") if is_utc else _get_tz(params.get("TZID"), local_tz)
        dt = datetime.datetime(y, m, d, hh, mm, ss, tzinfo=src_tz)
        return dt.astimezone(local_tz), False
    except Exception:
        return None, False


def _parse_duration(dur: str) -> datetime.timedelta:
    """Parse simple ISO-8601 iCal duration such as P1D, PT1H30M, PT45M."""
    s = dur.strip().upper()
    if not s or "P" not in s:
        return datetime.timedelta(hours=1)
    sign = -1 if s.startswith("-") else 1
    s = s.lstrip("+-P")
    days = hours = minutes = seconds = 0
    date_part, _, time_part = s.partition("T")
    num = ""
    for ch in date_part:
        if ch.isdigit():
            num += ch
        else:
            v = int(num or "0")
            num = ""
            if ch == "W":
                days += v * 7
            elif ch == "D":
                days += v
    num = ""
    for ch in time_part:
        if ch.isdigit():
            num += ch
        else:
            v = int(num or "0")
            num = ""
            if ch == "H":
                hours += v
            elif ch == "M":
                minutes += v
            elif ch == "S":
                seconds += v
    td = datetime.timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds)
    return sign * td if td.total_seconds() > 0 else datetime.timedelta(hours=1)


def _expand_rrule_fallback(
    dtstart: datetime.datetime,
    rrule_str: str,
    win_start: datetime.datetime,
    win_end: datetime.datetime,
    local_tz: ZoneInfo,
) -> list[datetime.datetime]:
    """Pure-Python RRULE expander for DAILY/WEEKLY/MONTHLY/YEARLY (no external packages needed)."""
    parts: dict[str, str] = {}
    for item in rrule_str.split(";"):
        if "=" in item:
            k, v = item.split("=", 1)
            parts[k.strip().upper()] = v.strip().upper()

    freq = parts.get("FREQ", "")
    interval = max(1, int(parts.get("INTERVAL", "1") or "1"))
    count = int(parts.get("COUNT", "0") or "0")
    until_dt: datetime.datetime | None = None
    if "UNTIL" in parts:
        u_dt, u_allday = _parse_ical_dt(parts["UNTIL"], {}, local_tz)
        if u_dt is not None:
            if u_allday:
                u_dt = u_dt + datetime.timedelta(days=1) - datetime.timedelta(seconds=1)
            until_dt = u_dt

    eff_end = min(win_end, until_dt) if until_dt is not None else win_end
    if eff_end < dtstart:
        return []

    out: list[datetime.datetime] = []

    if freq == "DAILY":
        if count == 0 and dtstart < win_start:
            delta_days = (win_start.date() - dtstart.date()).days
            steps = max(0, (delta_days // interval) - 1)
            cur = dtstart + datetime.timedelta(days=steps * interval)
        else:
            cur = dtstart
        emitted = 0
        for _ in range(5000):
            if cur > eff_end:
                break
            if count > 0 and emitted >= count:
                break
            if cur >= win_start - datetime.timedelta(days=1):
                out.append(cur)
            emitted += 1
            cur = dtstart.replace(tzinfo=None) + datetime.timedelta(days=((cur.date() - dtstart.date()).days + interval))
            cur = cur.replace(tzinfo=local_tz)
        return out

    if freq == "WEEKLY":
        byday_raw = parts.get("BYDAY", "")
        target_wdays = sorted(
            {_WEEKDAY_MAP[tok[-2:]] for tok in byday_raw.split(",") if len(tok) >= 2 and tok[-2:] in _WEEKDAY_MAP}
        )
        if not target_wdays:
            target_wdays = [dtstart.weekday()]

        week_monday = dtstart.date() - datetime.timedelta(days=dtstart.weekday())
        start_week_idx = 0
        if count == 0 and dtstart < win_start:
            delta_weeks = (win_start.date() - week_monday).days // 7
            start_week_idx = max(0, (delta_weeks // interval) - 1) * interval

        emitted = 0
        w_idx = start_week_idx
        for _ in range(2500):
            w_mon = week_monday + datetime.timedelta(weeks=w_idx)
            if datetime.datetime(w_mon.year, w_mon.month, w_mon.day, tzinfo=local_tz) > eff_end:
                break
            for wd in target_wdays:
                cand_d = w_mon + datetime.timedelta(days=wd)
                cand = datetime.datetime(
                    cand_d.year, cand_d.month, cand_d.day,
                    dtstart.hour, dtstart.minute, dtstart.second,
                    tzinfo=local_tz,
                )
                if cand < dtstart:
                    continue
                if cand > eff_end:
                    return out
                if count > 0 and emitted >= count:
                    return out
                if cand >= win_start - datetime.timedelta(days=1):
                    out.append(cand)
                emitted += 1
            w_idx += interval
        return out

    if freq == "MONTHLY":
        ym0 = dtstart.year * 12 + (dtstart.month - 1)
        ym_cur = ym0
        if count == 0 and dtstart < win_start:
            ym_w = win_start.year * 12 + (win_start.month - 1)
            steps = max(0, ((ym_w - ym0) // interval) - 1)
            ym_cur = ym0 + steps * interval
        emitted = 0
        for _ in range(1200):
            y, m0 = divmod(ym_cur, 12)
            m = m0 + 1
            last_d = pycal.monthrange(y, m)[1]
            if dtstart.day <= last_d:
                cand = datetime.datetime(
                    y, m, dtstart.day,
                    dtstart.hour, dtstart.minute, dtstart.second,
                    tzinfo=local_tz,
                )
                if cand > eff_end:
                    break
                if count > 0 and emitted >= count:
                    break
                if cand >= win_start - datetime.timedelta(days=1):
                    out.append(cand)
                emitted += 1
            ym_cur += interval
        return out

    if freq == "YEARLY":
        y = dtstart.year
        if count == 0 and y < win_start.year - 1:
            steps = max(0, ((win_start.year - 1 - y) // interval))
            y += steps * interval
        emitted = 0
        for _ in range(200):
            if y > eff_end.year + 1:
                break
            last_d = pycal.monthrange(y, dtstart.month)[1]
            day = min(dtstart.day, last_d)
            cand = datetime.datetime(
                y, dtstart.month, day,
                dtstart.hour, dtstart.minute, dtstart.second,
                tzinfo=local_tz,
            )
            if cand > eff_end:
                break
            if count > 0 and emitted >= count:
                break
            if cand >= win_start - datetime.timedelta(days=1):
                out.append(cand)
            emitted += 1
            y += interval
        return out

    return [dtstart] if win_start - datetime.timedelta(days=1) <= dtstart <= win_end else []


def _expand_rrule(
    dtstart: datetime.datetime,
    rrule_str: str,
    win_start: datetime.datetime,
    win_end: datetime.datetime,
    local_tz: ZoneInfo,
) -> list[datetime.datetime]:
    """Expand RRULE using python-dateutil if installed, otherwise pure-Python fallback."""
    try:
        from dateutil.rrule import rrulestr  # type: ignore

        naive_start = dtstart.replace(tzinfo=None)
        # Normalize UNTIL in rrule to naive local time so dateutil never mixes aware/naive
        rule_parts = []
        for tok in rrule_str.split(";"):
            if tok.upper().startswith("UNTIL="):
                u_val = tok.split("=", 1)[1]
                u_dt, u_allday = _parse_ical_dt(u_val, {}, local_tz)
                if u_dt is not None:
                    if u_allday:
                        u_dt = u_dt + datetime.timedelta(days=1) - datetime.timedelta(seconds=1)
                    rule_parts.append(f"UNTIL={u_dt.strftime('%Y%m%dT%H%M%S')}")
                    continue
            rule_parts.append(tok)
        clean_rule = ";".join(rule_parts)
        rule = rrulestr(clean_rule, dtstart=naive_start)
        lo = (win_start - datetime.timedelta(days=1)).replace(tzinfo=None)
        hi = win_end.replace(tzinfo=None)
        return [dt.replace(tzinfo=local_tz) for dt in rule.between(lo, hi, inc=True)]
    except Exception:
        return _expand_rrule_fallback(dtstart, rrule_str, win_start, win_end, local_tz)


def parse_ical_events(
    ics_text: str,
    *,
    now_dt: datetime.datetime,
    days_ahead: int = 7,
    tz_name: str = "Europe/Bratislava",
    cal_idx: int = 0,
) -> list[CalendarEvent]:
    """Parse an iCal feed and return upcoming events within [today .. today + days_ahead]."""
    local_tz = _get_tz(tz_name, ZoneInfo("Europe/Bratislava"))
    if now_dt.tzinfo is None:
        now_local = now_dt.replace(tzinfo=local_tz)
    else:
        now_local = now_dt.astimezone(local_tz)

    today_start = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    win_end = today_start + datetime.timedelta(days=max(1, int(days_ahead)))

    lines = _unfold_ical(ics_text)
    cal_name = ""
    raw_events: list[dict[str, object]] = []
    cur: dict[str, object] | None = None

    for line in lines:
        if line == "BEGIN:VEVENT":
            cur = {"exdates": []}
            continue
        if line == "END:VEVENT":
            if cur is not None:
                raw_events.append(cur)
                cur = None
            continue
        if ":" not in line:
            continue

        left, val = line.split(":", 1)
        segs = left.split(";")
        prop = segs[0].strip().upper()
        params: dict[str, str] = {}
        for p in segs[1:]:
            if "=" in p:
                pk, pv = p.split("=", 1)
                params[pk.strip().upper()] = pv.strip()

        if cur is None:
            if prop == "X-WR-CALNAME" and not cal_name:
                cal_name = _unescape_ical(val)
            continue

        if prop in ("UID", "SUMMARY", "LOCATION", "STATUS", "RRULE", "DURATION"):
            cur[prop] = val
        elif prop in ("DTSTART", "DTEND", "RECURRENCE-ID"):
            cur[prop] = (val, params)
        elif prop == "EXDATE":
            ex_list: list[tuple[str, dict[str, str]]] = cur["exdates"]  # type: ignore[assignment]
            for v_part in val.split(","):
                if v_part.strip():
                    ex_list.append((v_part.strip(), params))

    # Track RECURRENCE-ID overrides so we don't duplicate moved/modified recurring instances
    overrides: set[tuple[str, str]] = set()
    for ev in raw_events:
        uid = str(ev.get("UID", ""))
        rec = ev.get("RECURRENCE-ID")
        if uid and isinstance(rec, tuple):
            rdt, _ = _parse_ical_dt(rec[0], rec[1], local_tz)
            if rdt is not None:
                overrides.add((uid, rdt.strftime("%Y%m%d%H%M")))
                overrides.add((uid, rdt.strftime("%Y%m%d")))

    results: list[CalendarEvent] = []

    for ev in raw_events:
        if str(ev.get("STATUS", "")).strip().upper() == "CANCELLED":
            continue
        dtstart_raw = ev.get("DTSTART")
        if not isinstance(dtstart_raw, tuple):
            continue
        dt_start, all_day = _parse_ical_dt(dtstart_raw[0], dtstart_raw[1], local_tz)
        if dt_start is None:
            continue

        # Compute event duration
        dtend_raw = ev.get("DTEND")
        if isinstance(dtend_raw, tuple):
            dt_end, _ = _parse_ical_dt(dtend_raw[0], dtend_raw[1], local_tz)
            if dt_end is None or dt_end <= dt_start:
                dur = datetime.timedelta(days=1 if all_day else 0, hours=0 if all_day else 1)
            else:
                dur = dt_end - dt_start
        elif "DURATION" in ev:
            dur = _parse_duration(str(ev["DURATION"]))
        else:
            dur = datetime.timedelta(days=1 if all_day else 0, hours=0 if all_day else 1)

        summary = _unescape_ical(str(ev.get("SUMMARY", "") or "Bez názvu"))
        location = _unescape_ical(str(ev.get("LOCATION", "") or ""))
        uid = str(ev.get("UID", ""))
        rrule_str = str(ev.get("RRULE", "") or "").strip()

        if rrule_str:
            ex_keys: set[str] = set()
            for ex_val, ex_params in ev.get("exdates", []):  # type: ignore[union-attr]
                ex_dt, ex_ad = _parse_ical_dt(ex_val, ex_params, local_tz)
                if ex_dt is not None:
                    ex_keys.add(ex_dt.strftime("%Y%m%d") if (ex_ad or all_day) else ex_dt.strftime("%Y%m%d%H%M"))
            occurrences = _expand_rrule(dt_start, rrule_str, today_start, win_end, local_tz)
        else:
            ex_keys = set()
            occurrences = [dt_start]

        for occ_start in occurrences:
            occ_key = occ_start.strftime("%Y%m%d") if all_day else occ_start.strftime("%Y%m%d%H%M")
            if occ_key in ex_keys:
                continue
            if rrule_str and uid and ((uid, occ_key) in overrides or (uid, occ_start.strftime("%Y%m%d")) in overrides):
                continue

            occ_end = occ_start + dur
            # Filter to upcoming window: keep ongoing or future events within next `days_ahead` days
            if all_day:
                if occ_end <= today_start or occ_start >= win_end:
                    continue
            else:
                if occ_end <= now_local or occ_start >= win_end:
                    continue

            results.append(
                CalendarEvent(
                    summary=summary,
                    start_ts=occ_start.timestamp(),
                    end_ts=occ_end.timestamp(),
                    all_day=all_day,
                    location=location,
                    cal_idx=cal_idx,
                    cal_name=cal_name,
                )
            )

    results.sort(key=lambda e: (e.start_ts, 0 if e.all_day else 1, e.summary.lower()))
    return results


def refresh_calendar(cfg: CalendarConfig, state: AppState) -> bool:
    """Fetch all configured Google Calendar secret iCal feeds and publish upcoming 7-day events."""
    urls = [u for u in cfg.ical_urls if u]
    if not urls:
        with state.lock:
            state.calendar.configured = False
            state.calendar.valid = False
            state.calendar.events = []
            state.calendar.error = ""
            state.generation += 1
        return True

    local_tz = _get_tz(cfg.timezone, ZoneInfo("Europe/Bratislava"))
    now_local = datetime.datetime.now(local_tz)
    all_events: list[CalendarEvent] = []
    errors: list[str] = []
    ok_count = 0

    for idx, url in enumerate(urls):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Cache-Control": "no-cache"})
            with urllib.request.urlopen(req, timeout=12.0) as resp:
                raw = resp.read().decode("utf-8", errors="ignore")
            if "BEGIN:VCALENDAR" not in raw:
                errors.append(f"Kalendár #{idx + 1}: neplatný iCal")
                continue
            evs = parse_ical_events(
                raw,
                now_dt=now_local,
                days_ahead=cfg.days_ahead,
                tz_name=cfg.timezone,
                cal_idx=idx,
            )
            all_events.extend(evs)
            ok_count += 1
        except Exception as exc:
            errors.append(f"Kalendár #{idx + 1}: {str(exc)[:32]}")

    all_events.sort(key=lambda e: (e.start_ts, 0 if e.all_day else 1, e.summary.lower()))

    with state.lock:
        cal = state.calendar
        cal.configured = True
        if ok_count > 0:
            cal.valid = True
            cal.events = all_events[:40]
            cal.updated_at = time.time()
            cal.error = errors[0] if errors else ""
        else:
            cal.error = errors[0] if errors else "Nepodarilo sa načítať kalendár"
        state.generation += 1

    if ok_count > 0:
        print(f"[CALENDAR] Synced {ok_count}/{len(urls)} feeds -> {len(all_events)} events (next {cfg.days_ahead}d)")
        return True
    print(f"[CALENDAR] Sync failed: {errors}")
    return False
