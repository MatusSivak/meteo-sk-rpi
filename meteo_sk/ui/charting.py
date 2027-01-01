"""Shared touch selection and chart marks for the instrument-panel views."""
from PIL import ImageDraw
from .theme import HitZone, M_TXT, M_TXT_SUB, M_ACCENT, M_AMBER, draw_text, draw_glass_surface, FONTS


def select_index(fraction, count):
    if fraction is None or count <= 0:
        return None
    return min(count - 1, max(0, round(fraction * (count - 1))))


def select_zone(hits, box, key, left, right):
    hits.append(HitZone(*box, "chart_select", (key, left, right)))


def cursor_line(draw, x, top, bottom):
    x = round(x)
    for y in range(round(top), round(bottom), 7):
        draw.line((x, y, x, min(y + 4, round(bottom))), fill=(220, 237, 255), width=1)


def cursor_point(draw, x, y, color):
    x, y = round(x), round(y)
    draw.ellipse((x - 5, y - 5, x + 5, y + 5), fill=(15, 24, 37), outline=color, width=2)
    draw.ellipse((x - 2, y - 2, x + 2, y + 2), fill=M_TXT)


def readable(draw, text, x, y, width, size=12, color=M_TXT_SUB, anchor="lm"):
    text = str(text)
    font = FONTS.get(size, "medium")
    if font.getlength(text) > width:
        while text and font.getlength(text + "…") > width:
            text = text[:-1]
        text += "…"
    draw_text(draw, (x, y), text, size, color, "medium", anchor)


def empty_chart(canvas, title, detail="", error=False, box=(14, 52, 466, 260)):
    draw_glass_surface(canvas, box, radius=16, fill=(255, 255, 255, 17), shadow=False)
    d = ImageDraw.Draw(canvas)
    cx = (box[0] + box[2]) // 2
    cy = (box[1] + box[3]) // 2
    readable(d, title, cx, cy - 13, box[2] - box[0] - 25, 16, M_AMBER if error else M_TXT, "mm")
    if detail:
        readable(d, detail, cx, cy + 14, box[2] - box[0] - 25, 12, M_TXT_SUB, "mm")
