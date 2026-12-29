"""Full-screen slideshow and opt-in Home thumbnail."""

from functools import lru_cache
from io import BytesIO

from PIL import Image, ImageDraw, ImageFilter, ImageOps

from ...constants import VIEW_FRAME, VIEW_HOME
from ...services.frame import STORAGE_ERRORS
from ..theme import (
    HitZone,
    M_TXT,
    M_ACCENT,
    M_TXT_SUB,
    M_MINT,
    draw_text,
    draw_modern_dock,
    draw_glass_surface,
    make_ambient_bg,
)


@lru_cache(maxsize=3)
def fitted(frame, ident, fill, size):
    with Image.open(BytesIO(frame.jpeg(ident))) as image:
        if fill:
            return ImageOps.fit(image, size, method=Image.Resampling.LANCZOS)
        foreground = ImageOps.contain(image, size, method=Image.Resampling.LANCZOS)
        if foreground.size == size:
            return foreground
        backdrop = ImageOps.fit(image, (72, 48)).filter(ImageFilter.GaussianBlur(5))
        result = Image.blend(backdrop, Image.new("RGB", backdrop.size, (4, 9, 16)), 0.58).resize(size)
        result.paste(foreground, ((size[0] - foreground.width) // 2, (size[1] - foreground.height) // 2))
        return result


def widget(canvas, frame, box):
    mode = frame.mode
    if not mode.widget or mode.current is None:
        return False
    x, y, x1, y1 = box
    size = (x1 - x, y1 - y)
    try:
        picture = fitted(frame, mode.current, mode.fill, size)
    except (*STORAGE_ERRORS, ValueError):
        return False
    mask = Image.new("L", size)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size[0] - 1, size[1] - 1), radius=12, fill=255)
    canvas.paste(picture, (x, y), mask)
    return True


def render_frame(canvas, state, hits):
    frame = state.frame
    mode = frame.mode
    issue = frame.error
    if mode.current is not None:
        try:
            canvas.paste(fitted(frame, mode.current, mode.fill, canvas.size))
        except (*STORAGE_ERRORS, ValueError):
            issue = "Fotku sa nepodarilo načítať"
    if issue or mode.current is None:
        canvas.paste(
            make_ambient_bg(
                "photos",
                base=(8, 15, 28),
                glows=((140, 42, 270, (30, 100, 170), 105), (420, 240, 290, (16, 109, 91), 70)),
            )
        )
        d = ImageDraw.Draw(canvas)
        draw_glass_surface(
            canvas, (202, 39, 278, 99), radius=15, fill=(*M_ACCENT, 24), border=(*M_ACCENT, 155), shadow=False
        )
        d.ellipse((250, 51, 261, 62), fill=M_MINT)
        d.line([(214, 83), (231, 63), (244, 77), (252, 70), (266, 85)], fill=M_ACCENT, width=3)
        draw_text(d, (240, 132), "Fotorámik", 26, M_TXT, "bold", "mm")
        draw_text(d, (240, 175), issue or "V mobilnej správe otvor Fotky.", 16, M_MINT, "semibold", "mm")
        draw_text(d, (240, 201), "Vyber jednu fotku alebo spusti prezentáciu.", 14, M_TXT_SUB, "medium", "mm")
        draw_modern_dock(canvas, VIEW_FRAME, False, hits)
        return
    hits.append(HitZone(0, 0, 479, 319, "photo", "controls"))
    if not frame.controls_until:
        return
    total = len(mode.playlist)
    position = mode.playlist.index(mode.current) + 1
    d = ImageDraw.Draw(canvas)
    controls = [
        (14, 101, "Menu", "menu"),
        (109, 172, "‹", "prev"),
        (180, 300, "Pauza" if mode.playing else "Prehrať", "pause" if mode.playing else "play"),
        (308, 371, "›", "next"),
        (379, 466, "Celá" if mode.fill else "Vyplniť", "fit"),
    ]
    for left, right, label, action in controls:
        if total < 2 and action in ("prev", "next", "play", "pause"):
            continue
        draw_glass_surface(
            canvas,
            (left, 259, right, 306),
            radius=15,
            fill=(5, 13, 28, 217),
            border=(255, 255, 255, 64),
            shadow=False,
        )
        draw_text(
            d,
            ((left + right) // 2, 282),
            label,
            24 if len(label) == 1 else 15,
            M_MINT if action in ("play", "pause") else M_TXT,
            "semibold",
            "mm",
        )
        hits.append(HitZone(left, 250, right, 319, "photo", action))
    draw_glass_surface(
        canvas, (15, 13, 112, 47), radius=15, fill=(5, 13, 28, 204), border=(255, 255, 255, 50), shadow=False
    )
    draw_text(d, (63, 29), f"{position} / {total}", 14, M_TXT, "semibold", "mm")
    if VIEW_HOME in canvas.info.get("navigation_order", ()):
        draw_glass_surface(canvas, (369, 13, 466, 47), radius=15, fill=(5, 13, 28, 204), shadow=False)
        draw_text(d, (417, 29), "Domov", 14, M_MINT, "semibold", "mm")
        hits.append(HitZone(360, 0, 479, 55, "goto", VIEW_HOME))
