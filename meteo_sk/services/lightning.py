"""Read SHMÚ's LINET transparency layer and align it to each CMAX frame."""

import io
import math
import time
from http.client import HTTPException

import numpy as np
from PIL import Image

from .shmu import merc_y, _http_get_bytes

# Bounds of imageLinetBounds in SHMÚ's Leaflet radar viewer, distinct from CMAX.
WEST, EAST, SOUTH, NORTH = 16.0038, 22.9962, 47.3, 49.9


def decode(payload):
    with Image.open(io.BytesIO(payload)) as image:
        if image.format != "PNG" or not (100 <= image.width <= 2000 and 80 <= image.height <= 1200):
            raise ValueError("Invalid lightning layer")
        mask = np.array(image.convert("RGBA").getchannel("A")) >= 100
    # The product has an opaque black one-pixel frame and an antialiased edge.
    mask[:2] = mask[-2:] = False
    mask[:, :2] = mask[:, -2:] = False
    h, w = mask.shape
    if mask.sum() > w * h * 0.25:
        raise ValueError("Expected transparent overlay")
    # Use connected symbol centres, never count individual pixels as flashes.
    result = []
    top, bottom = merc_y(NORTH), merc_y(SOUTH)
    for y, x in zip(*np.nonzero(mask)):
        if not mask[y, x]:
            continue
        pending = [(int(x), int(y))]
        mask[y, x] = False
        sx = sy = count = 0
        while pending:
            a, b = pending.pop()
            sx += a
            sy += b
            count += 1
            for j in range(b - 1, b + 2):
                for i in range(a - 1, a + 2):
                    if mask[j, i]:
                        mask[j, i] = False
                        pending.append((i, j))
        lon = WEST + (EAST - WEST) * (sx / count + 0.5) / w
        lat = math.degrees(math.atan(math.sinh(math.radians(top - (top - bottom) * (sy / count + 0.5) / h))))
        result.append((lon, lat))
    return result


def nearest(points, lat, lon):
    if not (SOUTH <= lat <= NORTH and WEST <= lon <= EAST):
        return None
    scale = math.cos(math.radians(lat))
    return min((111.2 * math.hypot((x - lon) * scale, y - lat) for x, y in points), default=None)


def run_lightning(state):
    while not state.stop_event.is_set():
        state.lightning_wake.wait()
        state.lightning_wake.clear()
        with state.lock:
            todo = [f for f in state.radar.frames if f.strikes is None]
        for frame in todo:
            if state.stop_event.is_set():
                return
            name = time.strftime("linet.act.%Y%m%d.%H%M00.0.png", time.gmtime(frame.stamp))
            try:
                points = decode(
                    _http_get_bytes("https://www.shmu.sk/data/dataradary/data.lightning/" + name, timeout=6)
                )
            except (ValueError, OSError, HTTPException, Image.DecompressionBombError):
                continue
            with state.lock:
                frame.strikes = points
                state.generation += 1
