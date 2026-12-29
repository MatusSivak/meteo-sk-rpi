"""View 3: Modern 7-Day Google Calendar Agenda (Apple Calendar / Nest Hub style)."""

from __future__ import annotations

import datetime
import time

from PIL import Image, ImageDraw

from ...constants import VIEW_CALENDAR
from ...state import AppState, CalendarEvent
from ..theme import (
    HitZone,
    M_ACCENT,
    M_AMBER,
    M_CORAL,
    M_MINT,
    M_PURPLE,
    M_TXT,
    M_TXT_MUTED,
    M_TXT_SUB,
    draw_aa_circle,
    draw_glass_surface,
    draw_modern_dock,
    draw_text,
    draw_translucent_line,
    draw_translucent_pill,
    make_ambient_bg,
)

_WEEKDAYS_FULL_SK = ["Pondelok", "Utorok", "Streda", "Štvrtok", "Piatok", "Sobota", "Nedeľa"]
_WEEKDAYS_SHORT_SK = ["PO", "UT", "ST", "ŠT", "PI", "SO", "NE"]
_MONTHS_SK = [
    "", "Január", "Február", "Marec", "Apríl", "Máj", "Jún",
    "Júl", "August", "September", "Október", "November", "December",
]
_CAL_PALETTE = [M_ACCENT, M_MINT, M_AMBER, M_PURPLE, M_CORAL]


def _truncate(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[: max(1, max_chars - 1)].rstrip() + "…"


def _wrap_two_lines(text: str, max_per_line: int = 16) -> tuple[str, str]:
    words = text.split()
    if not words:
        return "", ""
    l1 = ""
    rest_idx = 0
    for i, w in enumerate(words):
        cand = f"{l1} {w}".strip()
        if len(cand) <= max_per_line or not l1:
            l1 = cand
            rest_idx = i + 1
        else:
            break
    if len(l1) > max_per_line:
        l1 = _truncate(l1, max_per_line)
    l2 = " ".join(words[rest_idx:])
    if l2:
        l2 = _truncate(l2, max_per_line)
    return l1, l2


def _day_badge(ev_date: datetime.date, today: datetime.date) -> tuple[str, tuple[int, int, int]]:
    delta = (ev_date - today).days
    if delta <= 0:
        return "DNES", M_MINT
    if delta == 1:
        return "ZAJTRA", M_AMBER
    wd = _WEEKDAYS_SHORT_SK[ev_date.weekday()]
    return f"{wd} {ev_date.day}.{ev_date.month}.", M_TXT_SUB


def _relative_label(ev: CalendarEvent, now_ts: float, today: datetime.date) -> tuple[str, tuple[int, int, int]]:
    start_dt = datetime.datetime.fromtimestamp(ev.start_ts)
    end_dt = datetime.datetime.fromtimestamp(ev.end_ts)
    if ev.all_day:
        delta = (start_dt.date() - today).days
        if delta <= 0:
            return "Dnes celý deň", M_MINT
        if delta == 1:
            return "Zajtra celý deň", M_AMBER
        return f"O {delta} dni", M_ACCENT

    if ev.start_ts <= now_ts < ev.end_ts:
        rem_min = max(1, int((ev.end_ts - now_ts) // 60))
        return f"TERAZ (ešte {rem_min}m)", M_MINT

    diff_s = max(0, int(ev.start_ts - now_ts))
    if diff_s < 3600:
        return f"O {max(1, diff_s // 60)} min", M_CORAL if diff_s < 900 else M_AMBER
    if start_dt.date() == today:
        h, m = divmod(diff_s // 60, 60)
        return f"O {h}h {m:02d}m", M_ACCENT
    delta = (start_dt.date() - today).days
    if delta == 1:
        return f"Zajtra {start_dt.strftime('%H:%M')}", M_AMBER
    return f"{_WEEKDAYS_SHORT_SK[start_dt.weekday()]} {start_dt.strftime('%H:%M')}", M_ACCENT


def _draw_cal_glyph(canvas: Image.Image, cx: int, cy: int, col: tuple[int, int, int]) -> None:
    d = ImageDraw.Draw(canvas)
    d.rounded_rectangle((cx - 12, cy - 10, cx + 12, cy + 12), radius=4, outline=(*col, 240), width=2)
    d.rectangle((cx - 11, cy - 9, cx + 11, cy - 3), fill=(*col, 210))
    d.line((cx - 6, cy - 13, cx - 6, cy - 8), fill=(*M_TXT, 240), width=2)
    d.line((cx + 6, cy - 13, cx + 6, cy - 8), fill=(*M_TXT, 240), width=2)
    for rx in (-5, 0, 5):
        for ry in (1, 6):
            d.rectangle((cx + rx - 1, cy + ry - 1, cx + rx + 1, cy + ry + 1), fill=(*M_TXT, 220))


def render_calendar(canvas: Image.Image, state: AppState, hits: list[HitZone]) -> None:
    with state.lock:
        cal = state.calendar
        configured = cal.configured
        valid = cal.valid
        events = list(cal.events)
        err = cal.error
        updated_at = cal.updated_at
        auto_cycle = state.auto_cycle

    now_dt = datetime.datetime.now()
    now_ts = time.time()
    today = now_dt.date()

    canvas.paste(
        make_ambient_bg(
            "cal_bg",
            base=(9, 12, 24),
            glows=(
                (90, 70, 210, (42, 92, 196), 82),
                (390, 240, 210, (112, 62, 186), 62),
            ),
        ),
        (0, 0),
    )

    # Unconfigured setup guidance card
    if not configured:
        draw_glass_surface(canvas, (26, 26, 454, 256), radius=20, fill=(255, 255, 255, 14), border=(255, 255, 255, 26))
        draw_aa_circle(canvas, 240, 78, 25, fill=(*M_ACCENT, 34), outline=(*M_ACCENT, 90), glow=(*M_ACCENT, 48))
        _draw_cal_glyph(canvas, 240, 78, M_ACCENT)
        draw = ImageDraw.Draw(canvas)
        draw_text(draw, (240, 122), "Google Kalendár (7 dní)", size=19, color=M_TXT, weight="semibold", anchor="mm")
        draw_text(draw, (240, 150), "Pripoj súkromnú iCal adresu do config.json:", size=12, color=M_ACCENT, weight="medium", anchor="mm")
        draw_text(draw, (240, 178), "1. Google Kalendár (web) → Nastavenia kalendára", size=11, color=M_TXT_SUB, anchor="mm")
        draw_text(draw, (240, 198), "2. Integrovať kalendár → Tajná adresa vo formáte iCal", size=11, color=M_TXT_SUB, anchor="mm")
        draw_text(draw, (240, 218), "3. Vlož URL do \"calendar\": { \"ical_urls\": [\"...\"] }", size=11, color=M_TXT_MUTED, anchor="mm")
        draw_modern_dock(canvas, VIEW_CALENDAR, auto_cycle, hits, ctx_label="Obnoviť", ctx_action="cal_refresh", ctx_color=M_ACCENT)
        return

    # Filter out any events that finished since last sync
    live_events: list[CalendarEvent] = []
    today_midnight = datetime.datetime(today.year, today.month, today.day).timestamp()
    for ev in events:
        if ev.all_day:
            if ev.end_ts > today_midnight:
                live_events.append(ev)
        else:
            if ev.end_ts > now_ts:
                live_events.append(ev)

    today_count = sum(
        1 for ev in live_events
        if datetime.datetime.fromtimestamp(ev.start_ts).date() <= today
    )

    # --- LEFT PANEL: Today Hero Date + Next Event Countdown ---
    draw_glass_surface(canvas, (14, 14, 162, 268), radius=18, fill=(255, 255, 255, 14), border=(255, 255, 255, 24))
    draw_translucent_pill(canvas, (36, 24, 140, 44), fill=(*M_CORAL, 46), radius=10)
    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (88, 34), _WEEKDAYS_FULL_SK[today.weekday()].upper(), size=10, color=M_CORAL, weight="bold", anchor="mm")
    draw_text(draw, (88, 76), f"{today.day}", size=46, color=M_TXT, weight="display_bold", anchor="mm")
    draw_text(draw, (88, 110), f"{_MONTHS_SK[today.month]} {today.year}", size=11, color=M_TXT_SUB, weight="medium", anchor="mm")

    draw_translucent_line(canvas, (28, 126, 148, 126), (255, 255, 255, 24))

    draw = ImageDraw.Draw(canvas)
    if not valid and err:
        draw_text(draw, (88, 144), "Chyba synchronizácie", size=10, color=M_AMBER, weight="semibold", anchor="mm")
        draw_text(draw, (88, 164), _truncate(err, 20), size=10, color=M_TXT_MUTED, anchor="mm")
    else:
        cnt_txt = f"{today_count} dnes  •  {len(live_events)} / 7d"
        draw_text(draw, (88, 142), cnt_txt, size=11, color=M_ACCENT if today_count > 0 else M_MINT, weight="semibold", anchor="mm")

    # Bottom sub-card inside Left Panel: Next upcoming event highlight
    if live_events:
        nxt = live_events[0]
        n_col = _CAL_PALETTE[nxt.cal_idx % len(_CAL_PALETTE)]
        rel_txt, rel_col = _relative_label(nxt, now_ts, today)
        draw_glass_surface(canvas, (22, 158, 154, 258), radius=13, fill=(*n_col, 24), border=(*n_col, 72), shadow=False)
        draw = ImageDraw.Draw(canvas)
        is_now = (not nxt.all_day) and (nxt.start_ts <= now_ts < nxt.end_ts)
        draw_text(draw, (32, 171), "PRÁVE TERAZ" if is_now else "NAJBLIŽŠIE", size=9, color=M_MINT if is_now else M_TXT_MUTED, weight="bold")
        draw_text(draw, (32, 186), rel_txt, size=11, color=rel_col, weight="semibold")
        l1, l2 = _wrap_two_lines(nxt.summary, 16)
        draw_text(draw, (32, 205), l1, size=12, color=M_TXT, weight="semibold")
        if l2:
            draw_text(draw, (32, 221), l2, size=12, color=M_TXT, weight="semibold")
        if not nxt.all_day:
            s_dt = datetime.datetime.fromtimestamp(nxt.start_ts)
            e_dt = datetime.datetime.fromtimestamp(nxt.end_ts)
            t_rng = f"{s_dt.strftime('%H:%M')} – {e_dt.strftime('%H:%M')}"
            draw_text(draw, (32, 241), t_rng, size=10, color=M_TXT_SUB, weight="medium")
        elif nxt.location:
            draw_text(draw, (32, 241), _truncate(nxt.location, 18), size=10, color=M_TXT_SUB, weight="medium")
    else:
        draw_glass_surface(canvas, (22, 158, 154, 258), radius=13, fill=(*M_MINT, 18), border=(*M_MINT, 56), shadow=False)
        draw_aa_circle(canvas, 88, 192, 14, fill=(*M_MINT, 40), outline=(*M_MINT, 120))
        draw = ImageDraw.Draw(canvas)
        draw_text(draw, (88, 192), "✓", size=16, color=M_MINT, weight="bold", anchor="mm")
        draw_text(draw, (88, 220), "Voľný týždeň", size=12, color=M_TXT, weight="semibold", anchor="mm")
        draw_text(draw, (88, 238), "Žiadne udalosti", size=10, color=M_TXT_SUB, anchor="mm")

    # --- RIGHT PANEL: Next 7 Days Agenda List ---
    draw_glass_surface(canvas, (172, 14, 466, 268), radius=18, fill=(255, 255, 255, 14), border=(255, 255, 255, 24))
    draw = ImageDraw.Draw(canvas)
    draw_text(draw, (186, 29), "Najbližších 7 dní", size=13, color=M_TXT, weight="semibold", anchor="lm")

    max_rows = 5
    extra_cnt = max(0, len(live_events) - max_rows)
    if extra_cnt > 0:
        hdr_right = f"+{extra_cnt} ďalších"
        hdr_col = M_ACCENT
    elif updated_at > 0:
        hdr_right = f"Sync {datetime.datetime.fromtimestamp(updated_at).strftime('%H:%M')}"
        hdr_col = M_TXT_MUTED
    else:
        hdr_right = "Načítavam..."
        hdr_col = M_AMBER
    draw_text(draw, (452, 29), hdr_right, size=10, color=hdr_col, weight="medium", anchor="rm")
    draw_translucent_line(canvas, (184, 43, 454, 43), (255, 255, 255, 24))

    if not live_events:
        draw = ImageDraw.Draw(canvas)
        if not valid and not err:
            draw_text(draw, (319, 148), "Synchronizujem Google Kalendár...", size=13, color=M_TXT_SUB, anchor="mm")
        elif err:
            draw_text(draw, (319, 142), "Nepodarilo sa načítať kalendár", size=13, color=M_AMBER, weight="semibold", anchor="mm")
            draw_text(draw, (319, 166), _truncate(err, 34), size=11, color=M_TXT_MUTED, anchor="mm")
        else:
            draw_text(draw, (319, 146), "Najbližších 7 dní nemáš žiadne udalosti", size=13, color=M_TXT_SUB, anchor="mm")
            draw_text(draw, (319, 168), "Uži si voľný týždeň!", size=11, color=M_MINT, anchor="mm")
    else:
        row_h = 43
        y_start = 48
        for idx, ev in enumerate(live_events[:max_rows]):
            ry = y_start + idx * row_h
            if idx > 0:
                draw_translucent_line(canvas, (186, ry - 2, 454, ry - 2), (255, 255, 255, 16))

            col = _CAL_PALETTE[ev.cal_idx % len(_CAL_PALETTE)]
            start_dt = datetime.datetime.fromtimestamp(ev.start_ts)
            end_dt = datetime.datetime.fromtimestamp(ev.end_ts)
            is_now = (not ev.all_day) and (ev.start_ts <= now_ts < ev.end_ts)

            # Vertical calendar color bar
            draw_translucent_pill(canvas, (184, ry + 5, 188, ry + 35), fill=(*col, 245), radius=2)

            day_txt, day_col = _day_badge(start_dt.date(), today)
            if is_now:
                time_txt = f"TERAZ • do {end_dt.strftime('%H:%M')}"
                time_col = M_MINT
            elif ev.all_day:
                time_txt = "Celý deň"
                time_col = M_TXT_SUB
            else:
                time_txt = f"{start_dt.strftime('%H:%M')}–{end_dt.strftime('%H:%M')}"
                time_col = M_ACCENT if start_dt.date() == today else M_TXT_SUB

            draw = ImageDraw.Draw(canvas)
            draw_text(draw, (198, ry + 11), day_txt, size=10, color=day_col, weight="bold", anchor="lm")
            draw_text(draw, (452, ry + 11), time_txt, size=10, color=time_col, weight="semibold", anchor="rm")

            title_str = ev.summary
            if ev.location:
                title_str = f"{ev.summary} • {ev.location}"
            draw_text(draw, (198, ry + 28), _truncate(title_str, 34), size=13, color=M_TXT, weight="semibold", anchor="lm")

    draw_modern_dock(canvas, VIEW_CALENDAR, auto_cycle, hits, ctx_label="Obnoviť", ctx_action="cal_refresh", ctx_color=M_ACCENT)
