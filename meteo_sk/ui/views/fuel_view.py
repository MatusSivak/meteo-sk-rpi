from datetime import date, timedelta
from PIL import ImageDraw
from ...constants import VIEW_FUEL
from ..charting import select_index, select_zone, cursor_line, cursor_point, empty_chart, readable
from ...services import markets, fuel
from ..theme import (
    HitZone,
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


def price_num(value, decimals=2):
    return "—" if value is None else f"{value:,.{decimals}f}".replace(",", " ").replace(".", ",")


def render_market(canvas,state,hits,key,history,days,cursor,auto):
    color={"brent":M_ACCENT,"gold":M_AMBER,"petrol":M_MINT,"diesel":M_ACCENT}[key]
    d=ImageDraw.Draw(canvas)
    spec=history[key]
    decimals=spec.get("decimals",2)
    name=spec.get("name") or markets.SOURCES[key][0]
    stamp=date.today()-timedelta(days=days)
    points=[(date.fromisoformat(day),v) for day,v in spec["points"] if date.fromisoformat(day)>=stamp]
    draw_glass_surface(canvas,(9,5,63,48),radius=10,fill=(*color,25),border=(*color,60),shadow=False)
    draw_text(d,(36,26),"‹ Späť",12,M_TXT,"semibold","mm")
    hits.append(HitZone(9,4,64,49,"market_back"))
    draw_text(d,(75,18),name,20,color,"display_semibold","lm")
    draw_text(d,(75,39),spec["label"] if spec["status"]!="Ukážka" else "Ukážka · "+spec["label"],11,M_TXT_SUB,"medium","lm")
    if points:
        first,last=points[0][0],points[-1][0]
        left,right,top,bottom=62,468,68,237
        positions=[(day-first).days/max(1,(last-first).days) for day,_ in points]
        chosen=len(points)-1 if cursor is None else min(range(len(points)),key=lambda i:abs(positions[i]-cursor))
        selected,value=points[chosen]
        draw_text(d,(468,17),price_num(value,decimals)+" "+spec["unit"],19,M_TXT,"semibold","rm")
        draw_text(d,(468,39),selected.strftime("%d.%m.%Y"),12,M_TXT_SUB,"medium","rm")
        lo,hi=min(v for _,v in points),max(v for _,v in points)
        pad=max((hi-lo)*.05,abs(hi)*.001,.01);lo-=pad;hi+=pad
        def yy(v):return bottom-(bottom-top)*(v-lo)/(hi-lo)
        for k in range(5):
            y=top+(bottom-top)*k/4
            d.line((left,y,right,y),fill=(45,65,84),width=1)
            tick=hi-(hi-lo)*k/4
            draw_text(d,(left-6,y),f"{tick:.3f}" if decimals==3 else f"{tick:,.0f}" if hi>=500 else f"{tick:.1f}",11,M_TXT_SUB,"medium","rm")
        xy=[(left+(right-left)*f,yy(v)) for f,(_,v) in zip(positions,points)]
        # Weekends and holidays retain their true elapsed time. Do not join
        # periods with more than a week of absent observations.
        for j in range(1,len(xy)):
            if (points[j][0]-points[j-1][0]).days<=spec.get("gap_days",7):
                d.line((xy[j-1],xy[j]),fill=color,width=2)
        if len(xy)==1:
            cursor_point(d,*xy[0],color)
        x,y=xy[chosen];cursor_line(d,x,top,bottom);cursor_point(d,x,y,color)
        select_zone(hits,(10,53,470,246),"market-"+key,left,right)
        draw_text(d,(left,250),first.strftime("%d.%m.%Y"),11,M_TXT_SUB,"medium","lm")
        draw_text(d,(right,250),last.strftime("%d.%m.%Y"),11,M_TXT_SUB,"medium","rm")
        draw_text(d,(240,250),f"{len(points)} údajov",10,M_TXT_SUB,"medium","mm")
    else:
        empty_chart(canvas,"História zatiaľ nie je dostupná",spec["status"],spec["stale"],box=(12,58,468,252))
    draw_text(d,(12,270),spec["source"],12,M_TXT_SUB,"medium","lm")
    draw_text(d,(468,270),spec["status"] if spec["stale"] or spec["status"]=="Ukážka" else ("EUR/l · týždenný priemer" if decimals==3 else "USD · orientačné ceny"),11,
              M_AMBER if spec["stale"] else M_TXT_SUB,"medium","rm")
    label={30:"30 dní",90:"90 dní",365:"1 rok"}[days]
    draw_modern_dock(canvas,VIEW_FUEL,auto,hits,label+" ›","market_range",color)



def render_fuel(canvas, state, hits):
    with state.lock:
        weeks = state.fuel_weeks
        rows = state.fuel_data[-weeks:]
        err = state.fuel_error
        auto = state.auto_cycle
        cursor = state.chart_selection.get("fuel")
        quotes = markets.snapshot(state.market_prices,state.market_errors,state.demo)
        selected=state.market_selected
        history=markets.historical_snapshot(state.market_history,state.market_history_errors,state.demo) if selected else {}
        if selected in fuel.DETAILS:
            history.update(fuel.historical_snapshot(state.fuel_data,state.fuel_error,state.demo))
        days=state.market_days
        market_cursor=state.chart_selection.get("market-"+selected) if selected else None
    canvas.paste(
        make_ambient_bg("fuel", glows=((65, 45, 250, (15, 111, 92), 90), (405, 102, 235, (34, 96, 182), 78)))
    )
    if selected in history:
        render_market(canvas,state,hits,selected,history,days,market_cursor,auto)
        return
    d = ImageDraw.Draw(canvas)
    draw_text(d, (15, 23), "Palivá a komodity", 21, M_TXT, "display_semibold", "lm")
    draw_text(d, (466, 23), "Slovensko / týž. priemer palív", 11, M_TXT_SUB, "medium", "rm")
    for i, quote in enumerate(quotes):
        x=12+i*232
        color=M_ACCENT if i==0 else M_AMBER
        draw_glass_surface(canvas,(x,107,x+224,150),radius=12,fill=(*color,16),border=(*color,50),shadow=False)
        text=quote["name"]+" · "+quote["source"]
        draw_text(d,(x+10,118),text,10,color,"semibold","lm")
        draw_text(d,(x+211,118),quote["stamp"],9,M_TXT_SUB,"medium","rm")
        readable(d,price_num(quote["value"])+" "+quote["unit"],x+10,136,188,16,M_TXT)
        draw_text(d,(x+211,137),"›",18,color,"bold","rm")
        if quote["stale"] or quote["unavailable"]:
            draw_text(d,(x+176,137),"!",12,M_AMBER,"bold","mm")
        hits.append(HitZone(x,106,x+224,151,"market_open",quote["id"]))
    if not rows:
        for i,(key,(name,_)) in enumerate(fuel.DETAILS.items()):
            x=12+i*232
            color=M_MINT if i==0 else M_ACCENT
            draw_glass_surface(canvas,(x,47,x+224,106),radius=13,fill=(*color,22),border=(*color,58),shadow=False)
            draw_text(d,(x+12,59),name+" ›",13,color,"semibold","lm")
            draw_text(d,(x+12,85),"Nedostupné" if err else "Načítavam…",14,M_TXT_SUB,"medium","lm")
            hits.append(HitZone(x,47,x+224,106,"market_open",key))
        draw_text(d, (240, 218), "Graf palív zatiaľ nie je dostupný", 12, M_TXT_SUB, "medium", "mm")
    else:
        latest = rows[-1][0]
        chosen = select_index(cursor, len(rows))
        shown = rows[-1] if chosen is None else rows[chosen]
        if (date.today() - latest).days > 16:
            err = "Staršie údaje"
        lo = min(min(r[1:]) for r in rows) - 0.025
        hi = max(max(r[1:]) for r in rows) + 0.025
        for i in range(3):
            y = 165 + 34 * i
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
                canvas, (x, 47, x + 224, 106), radius=13, fill=(*color, 22), border=(*color, 58), shadow=False
            )
            draw_text(d, (x + 12, 59), name+" ›", 13, color, "semibold", "lm")
            draw_text(
                d,
                (x + 210, 59),
                f"{change:+.1f} c/l".replace(".", ",") if change is not None else "—",
                11,
                M_CORAL if change is not None and change > 0 else M_MINT,
                "medium",
                "rm",
            )
            draw_text(d, (x + 12, 85), f"{value:.3f}".replace(".", ","), 26, M_TXT, "display_semibold", "lm")
            draw_text(d, (x + 90, 87), "€/l", 12, M_TXT_SUB, "medium", "lm")
            draw_text(
                d,
                (x + 210, 88),
                f"50 l  {50 * value:.2f} €".replace(".", ","),
                11,
                M_TXT_SUB,
                "medium",
                "rm",
            )
            hits.append(HitZone(x,47,x+224,106,"market_open","petrol" if j==1 else "diesel"))
            points = [
                (54 + 407 * k / max(1, len(rows) - 1), 233 - 68 * (r[j] - lo) / (hi - lo))
                for k, r in enumerate(rows)
            ]
            if len(points)>1:
                d.line(points, fill=color, width=2)
            x, y = points[-1]
            d.ellipse((x - 3, y - 3, x + 3, y + 3), fill=color)
            if chosen is not None:
                px,py = points[chosen]
                cursor_line(d, px, 164, 234)
                cursor_point(d, px, py, color)
        select_zone(hits, (12, 158, 468, 259), "fuel", 54, 461)
        if chosen is not None:
            draw_glass_surface(canvas, (148, 153, 332, 167), radius=6, fill=(9,17,29,235),
                               border=(*M_MINT, 100), shadow=False)
            draw_text(ImageDraw.Draw(canvas), (240, 160), shown[0].strftime("%d. %m. %Y")+" • vybraný týždeň", 10, M_TXT, "semibold", "mm")
        else:
            draw_text(d, (240, 157), "Ťukni do grafu", 10, M_TXT_SUB, "medium", "mm")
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
