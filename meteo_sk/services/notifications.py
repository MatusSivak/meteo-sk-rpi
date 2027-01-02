"""Local in-memory inbox. Keep events for the current session, up to 24 hours."""

import datetime
import time
from dataclasses import dataclass

from ..constants import (
    VIEW_PRINTER_CAM,
    VIEW_COMICS,
    VIEW_INTERNET,
    VIEW_RADAR_LOCAL,
    VIEW_WEATHER,
    VIEW_WASTE,
    WASTE_KINDS,
)
from .lightning import nearest


@dataclass
class Notice:
    at: float
    title: str
    body: str
    target: int
    unread: bool = True
    comic_source: int | None = None
    comic_id: str | None = None


def publish_comics(state, source, entries, now):
    """Use the existing inbox, badge and expiry; one notice per new issue."""
    if not entries:
        return
    from .comics import SOURCES
    with state.lock:
        items = [item for item in state.notices if item.at > now - 86400]
        present = {item.comic_id for item in items if item.target == VIEW_COMICS}
        for entry in sorted(entries, key=lambda x: x.at):
            if entry.id not in present:
                items.insert(0, Notice(now, f"Nový komiks · {SOURCES[source].short}",
                                       entry.title, VIEW_COMICS, True, source, entry.id))
                present.add(entry.id)
        state.notices = items[:48]
        state.inbox_page = 0
        state.generation += 1


class Monitor:
    def __init__(self):
        self.online = None
        self.printing = False
        self.alert = None
        self.near = False
        self.waste = None

    def update(self, state, now):
        with state.lock:
            items = [item for item in state.notices if item.at > now - 86400]
            changed = len(items) != len(state.notices)

            def add(title, body, target):
                nonlocal changed
                changed = True
                items.insert(0, Notice(now, title, body, target))

            online = state.net_stats.get("online")
            if online is not None and online != self.online:
                if not online:
                    add("Výpadok internetu", state.net_stats["status"], VIEW_INTERNET)
                elif self.online is False:
                    add("Internet je späť", "Kontrola spojenia prešla", VIEW_INTERNET)
                self.online = online

            ps = state.printer_status
            if ps.online:
                if self.printing and ps.state == "complete":
                    add("3D tlač dokončená", ps.filename or ps.model, VIEW_PRINTER_CAM)
                self.printing = ps.state in ("printing", "paused", "preparing")

            alert = state.alert
            if alert.valid and 0 <= now - alert.updated_at < 7200:
                current = (alert.event, alert.level) if alert.level else None
                if current and current != self.alert:
                    add(
                        f"Výstraha {alert.level}. stupňa",
                        f"{alert.event}  {alert.until}".strip(),
                        VIEW_WEATHER,
                    )
                self.alert = current

            frame = state.radar.frames[0] if state.radar.frames else None
            if frame and state.located and frame.strikes is not None and 0 <= now - frame.stamp < 1200:
                km = nearest(frame.strikes, state.home_lat, state.home_lon)
                near = km is not None and km <= 25
                if near and not self.near:
                    add("Blesky v okolí", f"Približne {round(km)} km od obce • SHMÚ", VIEW_RADAR_LOCAL)
                self.near = near

            today = datetime.date.fromtimestamp(now)
            day = (today - datetime.date(1970, 1, 1)).days + 1
            kinds = sorted({e.kind for e in state.waste.events if e.day_num == day})
            if kinds and self.waste != (day, kinds):
                add("Zajtra odvoz odpadu", ", ".join(WASTE_KINDS[k][0] for k in kinds), VIEW_WASTE)
                self.waste = day, kinds
            if changed:
                state.notices = items[:48]
                state.inbox_page = 0
                state.generation += 1


def run_notifications(state):
    monitor = Monitor()
    while not state.stop_event.wait(1):
        monitor.update(state, time.time())
