"""Film and series charts with touch tabs and five titles per page."""

import time
from pathlib import Path
from functools import lru_cache

from PIL import Image, ImageDraw

from ...constants import VIEW_MEDIA
from ...state import AppState
from ...services import weekly
from ...presentation import freshness
from ..theme import (
    FONTS,
    HitZone,
    M_ACCENT,
    M_AMBER,
    M_MINT,
    M_PURPLE,
    M_TXT,
    M_TXT_SUB,
    draw_glass_surface,
    draw_modern_dock,
    draw_text,
    make_ambient_bg,
)


@lru_cache(maxsize=1)
def tmdb_logo():
    path=Path(__file__).resolve().parents[2]/"assets"/"tmdb-logo.png"
    with Image.open(path) as im:
        pic=im.convert("RGBA")
        pic.thumbnail((62,45),Image.Resampling.LANCZOS)
        return pic

def _title(draw, name, y, width=327):
    for size in (16, 15, 14, 13):
        font = FONTS.get(size, "semibold")
        if font.getlength(name) <= width:
            draw_text(draw, (55, y), name, size, M_TXT, "semibold", "lm")
            return
    split = min(len(name), 58)
    while split > 1 and font.getlength(name[:split]) > width:
        split -= 1
    split = name.rfind(" ", 1, split + 1) if " " in name[1 : split + 1] else split
    draw_text(draw, (55, y - 8), name[:split], size, M_TXT, "semibold", "lm")
    rest = name[split:].strip()
    if font.getlength(rest) > width:
        rest = rest[:58]
        while rest and font.getlength(rest + "…") > width:
            rest = rest[:-1]
        rest += "…"
    draw_text(draw, (55, y + 8), rest, size, M_TXT, "semibold", "lm")


def render_media(canvas: Image.Image, state: AppState, hits: list[HitZone]) -> None:
    with state.lock:
        tab = state.media_tab
        is_weekly=state.media_weekly
        chart_qr=state.media_weekly_qr
        titles = state.weekly_titles[tab] if is_weekly else state.media[tab]
        page = state.media_page if len(titles) > 5 else 0
        updated, status = (state.weekly_at[tab],state.weekly_status[tab]) if is_weekly else (state.media_updated,state.media_status)
        auto = state.auto_cycle
        previous = None if is_weekly else state.previous_chart

    accent = M_MINT if tab else M_PURPLE
    canvas.paste(
        make_ambient_bg(
            "media",
            base=(9, 14, 27),
            glows=(
                (45, 50, 225, (88, 52, 140), 98),
                (435, 215, 260, (21, 86, 108), 75),
            ),
        ),
        (0, 0),
    )
    if state.detail_request:
        return detail(canvas, state, hits)
    draw = ImageDraw.Draw(canvas)
    if is_weekly:
        canvas.info["freshness"]={"text":"Ukážka","tone":"muted"} if state.demo else freshness(updated,time.time(),weekly.MAX_AGE,bool(status))
        if chart_qr:
            from .boardgames_view import qr
            qr(canvas,weekly.IMDB_CHARTS[tab],16,56,175)
            draw_text(draw,(205,68),"IMDb rebríček",19,M_AMBER,"bold","lm")
            draw_text(draw,(205,95),"Najpopulárnejšie "+("seriály" if tab else "filmy"),14,M_TXT,"medium","lm")
            draw_text(draw,(205,125),"Naskenuj telefónom",13,M_TXT_SUB,"medium","lm")
            draw_text(draw,(205,157),"TOP 10 v apke: TMDB",15,M_MINT,"bold","lm")
            draw_text(draw,(205,180),"Posledných 7 dní",13,M_TXT_SUB,"medium","lm")
            draw_glass_surface(canvas,(12,6,104,46),radius=11,fill=(*accent,43),shadow=False)
            draw_text(draw,(58,26),"‹ Späť",14,M_TXT,"semibold","mm")
            hits.append(HitZone(0,0,115,49,"weekly_chart_qr"))
            logo=tmdb_logo();canvas.paste(logo,(391,188),logo)
            for k,line in enumerate(_lines(weekly.NOTICE,12,450,2)):
                draw_text(draw,(14,247+k*17),line,12,M_TXT_SUB,"medium","lm")
            draw_modern_dock(canvas,VIEW_MEDIA,auto,hits,"Späť","weekly_chart_qr",accent)
            return
    draw_glass_surface(canvas, (12, 8, 226, 47), radius=13, fill=(255, 255, 255, 14), shadow=False)
    for i, label in enumerate(("Filmy", "Seriály")):
        x = 15 + i * 105
        if tab == i:
            draw_glass_surface(
                canvas,
                (x, 11, x + 102, 44),
                radius=11,
                fill=(*accent, 56),
                border=(*accent, 105),
                shadow=False,
            )
        draw_text(draw, (x + 51, 27), label, 15, M_TXT if tab == i else M_TXT_SUB, "semibold", "mm")
        hits.append(HitZone(x - 2, 0, x + 102, 52, "media_tab", i))
    for x,label,active,value in ((232,"48 h",not is_weekly,False),(299,"7 dní",is_weekly,True)):
        draw_glass_surface(canvas,(x,8,x+63,47),radius=10,fill=(*accent,55 if active else 18),border=(*accent,85 if active else 25),shadow=False)
        draw_text(draw,(x+31,27),label,13,accent if active else M_TXT_SUB,"bold","mm")
        hits.append(HitZone(x,0,x+63,52,"media_period",value))
    if len(titles) > 5:
        draw_glass_surface(canvas, (365, 8, 468, 47), radius=13, fill=(*M_ACCENT, 30), shadow=False)
        draw_text(draw, (417, 27), f"{page + 1} / 2    ›", 15, M_TXT, "semibold", "mm")
        hits.append(HitZone(359, 0, 479, 52, "media_page"))

    if not titles:
        draw_text(draw, (240, 139), status or "Žiadne tituly v tejto kategórii", 16, M_TXT, "semibold", "mm")
        if is_weekly and not state.weekly_configured:
            draw_text(draw,(240,164),"Nastavenia → API kľúče → TMDB",13,M_TXT_SUB,"medium","mm")
    for row, item in enumerate(titles[page * 5 : page * 5 + 5]):
        y = 76 + row * 41
        rank = page * 5 + row + 1
        if row:
            draw.line((16, y - 21, 463, y - 21), fill=(53, 59, 80))
        draw_text(
            draw,
            (29, y - 4 if previous else y),
            f"{rank:02d}",
            16,
            M_AMBER if rank == 1 else accent,
            "bold",
            "mm",
        )
        hits.append(HitZone(12, y - 19, 468, y + 19, "detail", (item, bool(tab))))
        if previous and previous[tab]:
            try:
                diff = previous[tab].index(item.title.casefold()) + 1 - rank
                trend = f"↑{diff}" if diff > 0 else (f"↓{-diff}" if diff else "–")
            except ValueError:
                trend = "NOVÉ"
            draw_text(
                draw, (29, y + 11), trend, 9, M_MINT if not trend.startswith("↓") else M_AMBER, "bold", "mm"
            )
        _title(draw, item.title, y, 315 if is_weekly else 327)
        if is_weekly:
            draw_text(draw,(462,y-6),item.rating+" / 10" if item.rating else "—",12,M_AMBER,"semibold","rm")
            draw_text(draw,(462,y+9),item.detail,11,M_TXT_SUB,"medium","rm")
        else:
            draw_text(draw, (462, y), item.detail, 13, M_TXT_SUB, "medium", "rm")

    draw_text(draw, (16, 272), "TMDB · TOP 10 / 7 dní" if is_weekly else "The Pirate Bay  •  Video", 11, M_MINT if is_weekly else M_TXT_SUB, "medium", "lm")
    if updated:
        info = _lines((status or "Aktualizované") + time.strftime("  %H:%M", time.localtime(updated)),11,288,1)[0]
        draw_text(draw, (464, 272), info, 11, M_AMBER if status else M_TXT_SUB, "medium", "rm")
    draw_modern_dock(canvas, VIEW_MEDIA, auto, hits, "IMDb QR" if is_weekly else "Obnoviť", "weekly_chart_qr" if is_weekly else "media_refresh", accent)


def _lines(text, size, width, max_lines, weight="medium"):
    font = FONTS.get(size, weight)
    lines = [""]
    for word in text.split():
        trial = (lines[-1] + " " + word).strip()
        if font.getlength(trial) <= width:
            lines[-1] = trial
        elif len(lines) < max_lines:
            lines.append(word)
        else:
            lines[-1] += "…"
            break
    for i, line in enumerate(lines):
        if font.getlength(line) > width:
            while line and font.getlength(line + "…") > width:
                line = line[:-1]
            lines[i] = line + "…"
    return lines


def detail(canvas, state, hits):
    with state.lock:
        item, series = state.detail_request
        obj, qr, auto = state.detail_data, state.detail_page, state.auto_cycle
    d = ImageDraw.Draw(canvas)
    draw_glass_surface(canvas, (12, 6, 104, 41), radius=11, fill=(*M_PURPLE, 43), shadow=False)
    draw_text(d, (57, 23), "‹  Späť", 14, M_TXT, "semibold", "mm")
    hits.append(HitZone(0, 0, 119, 47, "detail_back"))
    chart = not item.tmdb_id
    def technical(x,y,width):
        for i,(label,value) in enumerate((
            ("Seeders / Leechers", f"{item.seeders if item.seeders is not None else '—'} / {item.leechers if item.leechers is not None else '—'}"),
            ("Obraz",item.video_quality or "Neuvedené"),("Zvuk",item.audio_quality or "Neuvedené"))):
            draw_text(d,(x,y),label,11,M_TXT_SUB,"medium","lm")
            y += 14
            for line in _lines(value,12,width,2):
                draw_text(d,(x,y),line,12,M_TXT,"semibold","lm")
                y += 15
            y+=3
    if not obj or "error" in obj:
        draw_text(d, (240, 73), _lines(item.title, 17, 430, 1)[0], 17, M_TXT, "medium", "mm")
        draw_text(d, (240, 101), obj["error"] if obj else "Načítavam detail…", 14, M_AMBER, "medium", "mm")
        if chart:technical(22,134,430)
    elif qr==2 and obj.get("imdb_url"):
        from .boardgames_view import qr as draw_qr
        draw_qr(canvas,obj["imdb_url"],139,47,202)
        draw_text(d,(240,267),"IMDb · "+("vyhľadať titul" if "/find/" in obj["imdb_url"] else "otvoriť titul"),13,M_TXT,"medium","mm")
        hits.append(HitZone(120,45,359,280,"imdb_detail"))
    elif qr==1 and obj["qr"]:
        img = obj["qr"]
        canvas.paste(img, ((480 - img.width) // 2, 40))
        draw_text(d, (240, 273), "Naskenuj pre trailer na YouTube", 13, M_TXT, "medium", "mm")
        hits.append(HitZone(120, 45, 359, 280, "trailer"))
    else:
        source = "TMDB  •  JustWatch" if obj["source"] == "TMDB" else "Cinemeta  •  IMDb"
        if obj.get("imdb_url"):
            draw_glass_surface(canvas,(366,6,468,41),radius=11,fill=(*M_AMBER,35),shadow=False)
            draw_text(d,(417,23),"IMDb QR",13,M_AMBER,"semibold","mm")
            hits.append(HitZone(354,0,479,48,"imdb_detail"))
            draw_text(d,(350,23),("TMDB" if obj["source"]=="TMDB" else "IMDb") if chart else source,11,M_TXT_SUB,"medium","rm")
        else:draw_text(d, (462, 23), source, 12, M_TXT_SUB, "medium", "rm")
        if obj["cover"]:
            canvas.paste(obj["cover"], (14, 51))
        else:
            draw_glass_surface(canvas, (14, 51, 144, 246), radius=14, fill=(*M_PURPLE, 32), shadow=False)
            draw_text(d, (79, 151), "Seriál" if series else "Film", 18, M_TXT_SUB, "semibold", "mm")
        for i, line in enumerate(_lines(obj["title"], 19, 305, 2, "bold")):
            draw_text(d, (158, 59 + 22 * i), line, 19, M_TXT, "bold", "lm")
        label = "  •  ".join(v for v in [obj["year"], obj["runtime"], item.detail if series and not item.tmdb_id else ""] if v)
        draw_text(d, (158, 105), label, 13, M_MINT, "semibold", "lm")
        draw_text(
            d, (158, 125), _lines(", ".join(obj["genres"]), 12, 305, 1)[0], 12, M_TXT_SUB, "medium", "lm"
        )
        if chart and qr!=3:
            technical(158,140,305)
            draw_glass_surface(canvas,(154,6,249,41),radius=11,fill=(*M_PURPLE,43),shadow=False)
            draw_text(d,(201,23),"Popis filmu",12,M_TXT,"semibold","mm")
            hits.append(HitZone(150,0,252,48,"release_meta"))
        else:
            if chart:
                draw_glass_surface(canvas,(154,6,249,41),radius=11,fill=(*M_PURPLE,43),shadow=False)
                draw_text(d,(201,23),"Vydanie",12,M_TXT,"semibold","mm")
                hits.append(HitZone(150,0,252,48,"release_meta"))
            for i, line in enumerate(_lines(obj["desc"] or "Popis nie je dostupný.", 13, 306, 6)):
                draw_text(d, (158, 150 + 17 * i), line, 13, M_TXT, "medium", "lm")
            platforms = ", ".join(obj["providers"]) or "Bez údajov o predplatnom"
            draw_text(d, (158, 264), _lines("SK  •  " + platforms, 12, 307, 1)[0], 12, M_MINT, "medium", "lm")
        rating = obj.get("imdb_rating") or obj["rating"]
        score_label = "IMDb " if obj.get("imdb_rating") else "TMDB " if obj["source"]=="TMDB" else ""
        draw_text(d, (79, 264), score_label+rating+"/10" if rating else "Bez hodnotenia", 12, M_AMBER, "bold", "mm")
    has_qr = obj and obj.get("qr")
    draw_modern_dock(
        canvas,
        VIEW_MEDIA,
        auto,
        hits,
        "Detail" if qr in (1,2) else "Trailer QR" if has_qr else "IMDb QR" if obj and obj.get("imdb_url") else "Späť",
        "imdb_detail" if qr==2 else "trailer" if qr==1 or has_qr else "imdb_detail" if obj and obj.get("imdb_url") else "detail_back",
        M_PURPLE,
    )
