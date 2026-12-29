"""Small, local-only photo album. Only explicit changes write to the SD card."""

from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass, replace
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import threading
import time

from PIL import Image, ImageOps

MAX_PHOTOS = 100
MAX_UPLOAD = 1024 * 1024
INTERVALS = (5, 10, 30, 60, 300, 900)
STORAGE_ERRORS = (OSError, sqlite3.Error)


def prepare_photo(raw):
    """Only decode small browser-rendered JPEGs. Never retain metadata or original filenames."""
    if not raw or len(raw) > MAX_UPLOAD:
        raise ValueError
    try:
        with Image.open(BytesIO(raw), formats=["JPEG"]) as image:
            if max(image.size) > 1280:
                raise ValueError
            # Copy pixels into a fresh RGB image to discard profiles, EXIF and comments.
            source = ImageOps.exif_transpose(image)
            clean = Image.new("RGB", source.size)
            clean.paste(source.convert("RGB"))
            result = BytesIO()
            clean.save(result, format="JPEG", quality=90)
            thumbnail = BytesIO()
            ImageOps.fit(clean, (216, 144)).save(thumbnail, format="JPEG", quality=82)
            return result.getvalue(), thumbnail.getvalue()
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError from exc


@dataclass(frozen=True)
class Playback:
    playlist: tuple[int, ...] = ()
    current: int | None = None
    playing: bool = False
    interval: int = 10
    fill: bool = False
    widget: bool = False


class PhotoFrame:
    def __init__(self, root: Path | None = None):
        self.lock = threading.RLock()
        self.path = root / ".meteo-admin" / "album.sqlite3" if root else None
        self.ids = ()
        self.mode = Playback()
        self.deadline = 0
        self.controls_until = 0
        self.error = ""
        if self.path and self.path.exists():
            try:
                with self.db() as db:
                    self.ids = tuple(row[0] for row in db.execute("SELECT id FROM photos ORDER BY id"))
                    record = db.execute("SELECT settings FROM player WHERE id=1").fetchone()
                    if record:
                        values = json.loads(record[0])
                        values["playlist"] = tuple(values["playlist"])
                        self.mode = Playback(**values)
                        self.validate(self.mode, self.ids)
            except (*STORAGE_ERRORS, ValueError, TypeError, KeyError):
                self.error = "Album sa nepodarilo načítať"
                self.ids = ()
                self.mode = Playback()
        self.deadline = time.monotonic() + self.mode.interval

    @contextmanager
    def db(self):
        if not self.path or self.error:
            raise OSError("Album unavailable")
        self.path.parent.mkdir(mode=0o700, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=2)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute(
                "CREATE TABLE IF NOT EXISTS photos(id INTEGER PRIMARY KEY AUTOINCREMENT, jpeg BLOB NOT NULL, thumb BLOB NOT NULL)"
            )
            db.execute("CREATE TABLE IF NOT EXISTS player(id INTEGER PRIMARY KEY, settings TEXT NOT NULL)")
            yield db

    @staticmethod
    def validate(mode, ids):
        if (
            type(mode.interval) is not int
            or mode.interval not in INTERVALS
            or any(type(v) is not bool for v in (mode.playing, mode.fill, mode.widget))
            or len(mode.playlist) > len(ids)
            or any(type(i) is not int or i not in ids for i in mode.playlist)
            or len(set(mode.playlist)) != len(mode.playlist)
            or (
                mode.current is not None
                and (type(mode.current) is not int or mode.current not in mode.playlist)
            )
            or bool(mode.playlist) != (mode.current is not None)
            or (mode.playing and len(mode.playlist) < 2)
        ):
            raise ValueError

    def status(self):
        with self.lock:
            return dict(ids=self.ids, maximum=MAX_PHOTOS, **asdict(self.mode), error=self.error)

    def add(self, raw):
        photo, thumb = prepare_photo(raw)
        with self.lock:
            if len(self.ids) >= MAX_PHOTOS:
                raise OverflowError
            with self.db() as db:
                ident = db.execute("INSERT INTO photos(jpeg,thumb) VALUES(?,?)", (photo, thumb)).lastrowid
            self.ids += (ident,)
            return ident

    def jpeg(self, ident, thumbnail=False):
        with self.lock:
            if type(ident) is not int or ident not in self.ids:
                raise ValueError
            with self.db() as db:
                query = (
                    "SELECT thumb FROM photos WHERE id=?"
                    if thumbnail
                    else "SELECT jpeg FROM photos WHERE id=?"
                )
                row = db.execute(query, (ident,)).fetchone()
                if not row:
                    raise ValueError
                return row[0]

    def change(self, action, data=None):
        with self.lock:
            data = data or {}
            mode, ids = self.mode, self.ids
            if action == "show":
                selected = data.get("ids")
                if not isinstance(selected, list) or not selected or len(selected) > MAX_PHOTOS:
                    raise ValueError
                if any(type(i) is not int or i not in ids for i in selected):
                    raise ValueError
                # A single tap pins one photo. Swiping can still browse the entire album.
                playlist = tuple(selected) if len(selected) > 1 else ids
                mode = replace(mode, playlist=playlist, current=selected[0], playing=len(selected) > 1)
            elif action == "settings":
                mode = replace(
                    mode,
                    interval=data.get("interval", mode.interval),
                    fill=data.get("fill", mode.fill),
                    widget=data.get("widget", mode.widget),
                )
            elif action == "delete":
                ident = data.get("id")
                if type(ident) is not int or ident not in ids:
                    raise ValueError
                ids = tuple(i for i in ids if i != ident)
                playlist = tuple(i for i in mode.playlist if i != ident)
                current = mode.current if mode.current in playlist else next(iter(playlist), None)
                mode = replace(
                    mode, playlist=playlist, current=current, playing=mode.playing and len(playlist) > 1
                )
            elif action in ("next", "prev") and mode.playlist:
                mode = self.step(1 if action == "next" else -1)
            elif action in ("play", "pause") and mode.playlist:
                mode = replace(mode, playing=action == "play")
            else:
                raise ValueError
            self.validate(mode, ids)
            with self.db() as db:
                if action == "delete":
                    db.execute("DELETE FROM photos WHERE id=?", (ident,))
                db.execute(
                    "INSERT OR REPLACE INTO player(id,settings) VALUES(1,?)", (json.dumps(asdict(mode)),)
                )
            self.ids, self.mode = ids, mode
            self.deadline = time.monotonic() + mode.interval

    def step(self, delta):
        order = self.mode.playlist
        pos = order.index(self.mode.current)
        return replace(self.mode, current=order[(pos + delta) % len(order)])

    def tick(self, now, fullscreen, home):
        with self.lock:
            dirty = False
            if self.controls_until and now >= self.controls_until:
                self.controls_until = 0
                dirty = fullscreen
            if self.mode.playing and now >= self.deadline and (fullscreen or (home and self.mode.widget)):
                self.mode = self.step(1)
                self.deadline = now + self.mode.interval
                dirty = True
            return dirty
