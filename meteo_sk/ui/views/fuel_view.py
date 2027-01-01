from datetime import date
from PIL import ImageDraw
from ...constants import VIEW_FUEL
from ..charting import select_index, select_zone, cursor_line, cursor_point, empty_chart
from ..theme import (
    M_TXT,
    M_TXT_SUB,
    M_AMBER,
    M_MINT,
    M_CORAL,
    M_ACCENT,
    draw_text,
    make_ambient_bg,
    draw_glass_surface,
    draw_modern_dock,
)


def render_fuel(canvas, state, hits):
    with state.lock:
        weeks = state.fuel_weeks
        rows = state.fuel_data[-weeks:]
        err = state.fuel_error
        auto = state.auto_cycle
        cursor = state.chart_selection.get("fuel")
    canvas.paste(
        make_ambient_bg("fuel", glows=((65, 45, 250, (15, 111, 92), 90), (405, 102, 235, (34, 96, 182), 78)))
    )
    d = ImageDraw.Draw(canvas)
    draw_text(d, (15, 23), "Ceny palív", 21, M_TXT, "display_semibold", "lm")
    draw_text(d, (466, 23), "Slovensko   /   týždenný priemer", 13, M_TXT_SUB, "medium", "rm")
    if not rows:
        empty_chart(canvas, "Ceny palív nedostupné" if err else "Načítavam ceny palív…", err, bool(err))
    else:
        latest = rows[-1][0]
        chosen = select_index(cursor, len(rows))
        shown = rows[-1] if chosen is None else rows[chosen]
        if (date.today() - latest).days > 16:
            err = "Staršie údaje"
        lo = min(min(r[1:]) for r in rows) - 0.025
        hi = max(max(r[1:]) for r in rows) + 0.025
        for i in range(3):
            y = 159 + 37 * i
            draw_text(
                d, (45, y), f"{hi - i * (hi - lo) / 2:.2f}".replace(".", ","), 11, M_TXT_SUB, "medium", "rm"
            )
            d.line((54, y, 461, y), fill=(53, 65, 85))
        for j, name, color in [(1, "Benzín 95", M_MINT), (2, "Nafta", M_ACCENT)]:
            x = 12 + (j - 1) * 232
            value = shown[j]
            i = len(rows)-1 if chosen is None else chosen
            change = 100 * (value - rows[i-1][j]) if i > 0 else None
            draw_glass_surface(
                canvas, (x, 47, x + 224, 139), radius=16, fill=(*color, 22), border=(*color, 58), shadow=False
            )
            draw_text(d, (x + 13, 67), name, 15, color, "semibold", "lm")
            draw_text(
                d,
                (x + 210, 67),
                f"{change:+.1f} c/l".replace(".", ",") if change is not None else "—",
                13,
                M_CORAL if change is not None and change > 0 else M_MINT,
                "medium",
                "rm",
            )
            draw_text(d, (x + 12, 102), f"{value:.3f}".replace(".", ","), 32, M_TXT, "display_semibold", "lm")
            draw_text(d, (x + 104, 104), "€/l", 14, M_TXT_SUB, "medium", "lm")
            draw_text(
                d,
                (x + 210, 114),
                f"50 l  {50 * value:.2f} €".replace(".", ","),
                12,
                M_TXT_SUB,
                "medium",
                "rm",
            )
            points = [
                (54 + 407 * k / max(1, len(rows) - 1), 233 - 74 * (r[j] - lo) / (hi - lo))
                for k, r in enumerate(rows)
            ]
            if len(points)>1:
                d.line(points, fill=color, width=2)
            x, y = points[-1]
            d.ellipse((x - 3, y - 3, x + 3, y + 3), fill=color)
            if chosen is not None:
                px,py = points[chosen]
                cursor_line(d, px, 158, 234)
                cursor_point(d, px, py, color)
        select_zone(hits, (12, 145, 468, 259), "fuel", 54, 461)
        if chosen is not None:
            draw_glass_surface(canvas, (148, 143, 332, 161), radius=6, fill=(9,17,29,235),
                               border=(*M_MINT, 100), shadow=False)
            draw_text(ImageDraw.Draw(canvas), (240, 152), shown[0].strftime("%d. %m. %Y")+" • vybraný týždeň", 10, M_TXT, "semibold", "mm")
        else:
            draw_text(d, (240, 149), "Ťukni do grafu", 10, M_TXT_SUB, "medium", "mm")
        for x, day, anchor in [(54, rows[0][0], "lm"), (462, latest, "rm")]:
            draw_text(d, (x, 247), day.strftime("%d. %m. %Y"), 11, M_TXT_SUB, "medium", anchor)
        draw_text(d, (15, 270), "Oil Bulletin  •  fuel-prices.eu", 11, M_TXT_SUB, "medium", "lm")
        draw_text(
            d,
            (466, 270),
            err or "Zmena oproti minulému týždňu",
            11,
            M_AMBER if err else M_TXT_SUB,
            "medium",
            "rm",
        )
    draw_modern_dock(canvas, VIEW_FUEL, auto, hits, f"{weeks} týž. ›", "fuel_range", M_MINT)
