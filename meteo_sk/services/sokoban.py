"""Offline, original daily Sokoban. One authoritative session for Pi and web."""
from collections import deque
from datetime import date, datetime, timedelta
from functools import lru_cache
import json
from pathlib import Path
import secrets
from zoneinfo import ZoneInfo

DIRECTIONS = {"u": -7, "d": 7, "l": -1, "r": 1}
START = date(2026, 12, 28)
MAX_MOVES = 4096
MAX_RECORDS = 730
LOCAL = ZoneInfo("Europe/Bratislava")

def today():
    return datetime.now(LOCAL).date()

@lru_cache(maxsize=1)
def catalog():
    return tuple(tuple(entry) for entry in json.loads(
        (Path(__file__).parent.parent / "assets" / "sokoban.json").read_text()))

def daily(day):
    return catalog()[(day - START).days % len(catalog())]

def unpack(layout):
    return (frozenset(i for i, x in enumerate(layout) if x != "#"),
            frozenset(i for i, x in enumerate(layout) if x in ".*+"),
            frozenset(i for i, x in enumerate(layout) if x in "$*"),
            next(i for i, x in enumerate(layout) if x in "@+"))

def step(walk, boxes, p, direction):
    d = DIRECTIONS.get(direction)
    if d is None or p + d not in walk:
        return None
    target = p + d
    if target in boxes:
        dest = target + d
        if dest not in walk or dest in boxes:
            return None
        boxes = boxes - {target} | {dest}
    return boxes, target

def walking_path(walk, boxes, p, target):
    """Tap reachable floor to walk there, never push an unexpected crate."""
    if target in boxes or target not in walk:
        return None
    queue = deque([(p, "")]); seen = {p}
    while queue:
        pos, path = queue.popleft()
        if pos == target:
            return path
        for direction, d in DIRECTIONS.items():
            n = pos + d
            if n in walk and n not in boxes and n not in seen:
                queue.append((n, path + direction)); seen.add(n)
    return None

class Session:
    def __init__(self, clock=today):
        self.clock = clock
        self.day = None
        self.path = None
        self.rev = secrets.randbelow(1 << 30)
        self.records = {}
        self.history = []
        self.moves = ""
        self.message = ""
        self.storage_error = False

    def ensure_today(self):
        day = self.clock()
        if day != self.day:
            self.day = day
            layout, self.optimal = daily(day)
            self.walk, self.goals, self.start_boxes, self.start_player = unpack(layout)
            self.reset()
            self.save()

    def reset(self):
        self.boxes, self.player = self.start_boxes, self.start_player
        self.history = []
        self.moves = ""
        self.message = "Dostaň debny na zelené ciele."
        self.rev += 1

    @property
    def done(self):
        return self.boxes == self.goals

    def apply(self, direction):
        if self.done or len(self.moves) >= MAX_MOVES:
            return False
        moved = step(self.walk, self.boxes, self.player, direction)
        if moved is None:
            return False
        self.history.append((self.boxes, self.player))
        self.boxes, self.player = moved
        self.moves += direction
        return True

    def save(self):
        if self.path is None or self.day is None:
            return
        from ..config import write_private
        payload = {"date": self.day.isoformat(), "moves": self.moves, "records": self.records}
        try:
            write_private(self.path, json.dumps(payload, separators=(",", ":")).encode())
            self.storage_error = False
        except OSError:
            self.storage_error = True

    def attach(self, path):
        # Called at startup; demo sessions never attach or touch real data.
        self.path = Path(path)
        self.ensure_today_if_initial()
        try:
            data = json.loads(self.path.read_text())
            records = data.get("records", {})
            if isinstance(records, dict):
                self.records = {k: v for k,v in sorted(records.items())[-MAX_RECORDS:]
                                if self.valid_record(k, v)}
            moves = data.get("moves", "")
            if data.get("date") == self.day.isoformat() and isinstance(moves,str) and len(moves)<=MAX_MOVES:
                self.reset()
                for d in moves:
                    if d not in DIRECTIONS or not self.apply(d):
                        self.reset()
                        break
                else:
                    self.message = "Vyriešené!" if self.done else "Pokračuj v úlohe."
        except (OSError, ValueError, TypeError, AttributeError):
            pass
        self.save()

    def ensure_today_if_initial(self):
        # Do not overwrite existing progress before reading it.
        old = self.path
        self.path = None
        try:
            self.ensure_today()
        finally:
            self.path = old

    @staticmethod
    def valid_record(key, value):
        try:
            day = date.fromisoformat(key)
            return type(value) is int and day.isoformat()==key and daily(day)[1]<=value<=MAX_MOVES
        except (ValueError, TypeError):
            return False

    def command(self, kind, value=None):
        self.ensure_today()
        if kind == "reset":
            self.reset()
        elif kind == "undo":
            if self.history:
                self.boxes,self.player = self.history.pop()
                self.moves = self.moves[:-1]
                self.message = "Ťah vrátený."
        elif kind in ("move", "cell") and not self.done:
            directions = ""
            if kind == "move" and isinstance(value,str) and value in DIRECTIONS:
                directions = value
            elif kind == "cell" and type(value) is int and 0<=value<49:
                delta = value - self.player
                if delta in DIRECTIONS.values():
                    directions = next(d for d,n in DIRECTIONS.items() if n==delta)
                else:
                    directions = walking_path(self.walk,self.boxes,self.player,value) or ""
            moved = False
            for d in directions:
                moved = self.apply(d) or moved
            self.message = "Tam sa nedá ísť." if not moved else "Dostaň debny na zelené ciele."
        if self.done:
            key = self.day.isoformat()
            self.records[key] = min(self.records.get(key,MAX_MOVES),len(self.moves))
            self.records = dict(sorted(self.records.items())[-MAX_RECORDS:])
            self.message = "Perfektné minimum!" if len(self.moves)==self.optimal else "Vyriešené!"
        self.rev += 1
        self.save()

    def snapshot(self):
        self.ensure_today()
        key=self.day.isoformat()
        prev=self.day if key in self.records else self.day-timedelta(days=1)
        streak=0
        while prev.isoformat() in self.records:
            streak+=1;prev-=timedelta(days=1)
        return dict(id=key, revision=self.rev, walls=sorted(set(range(49))-self.walk),
                    goals=sorted(self.goals), boxes=sorted(self.boxes), player=self.player,
                    moves=len(self.moves), placed=len(self.boxes&self.goals), total=len(self.goals),
                    optimal=self.optimal, best=self.records.get(key), streak=streak,
                    solved=len(self.records), done=self.done, undo=bool(self.history),
                    difficulty=("Ľahká" if self.day.weekday()<2 else "Stredná" if self.day.weekday()<4 else "Ťažká"),
                    message=self.message, storage_error=self.storage_error)
