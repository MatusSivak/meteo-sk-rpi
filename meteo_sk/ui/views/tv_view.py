"""Compact current-only television guide for the 480×320 display."""
from __future__ import annotations
import datetime as dt
import time
from PIL import ImageDraw
from ...constants import VIEW_TV
from ...services.commute import LOCAL
from ...services.tvguide import snapshot
from ..theme import HitZone,M_AMBER,M_MINT,M_PURPLE,M_TXT,M_TXT_SUB,draw_text,draw_modern_dock,make_ambient_bg
from .boardgames_view import button,card,text,qr
from .media_view import _lines


def hhmm(stamp):
    return dt.datetime.fromtimestamp(stamp,LOCAL).strftime("%H:%M")


def rating_text(row):
    r=row.get("rating")
    return r["source"]+" "+r["value"]+"/10" if r else ""


def render_tv(canvas,state,hits):
    canvas.paste(make_ambient_bg("tv",base=(11,15,26),glows=((65,70,200,(85,45,138),55),(420,240,240,(26,95,118),45))))
    now=time.time();data=snapshot(state,now)
    with state.lock:
        group=state.tv_group;page=state.tv_page;auto=state.auto_cycle;selected=state.tv_selected
    groups=data["groups"];rows=groups[group]["rows"]
    d=ImageDraw.Draw(canvas)
    row=next((r for r in rows if r["id"]==selected and r["title"]),None)
    if row:
        button(canvas,hits,(8,6,96,44),"‹ Teraz","tv_select",None,M_MINT)
        text(d,110,24,row["channel"],350,19,M_PURPLE,"bold")
        card(canvas,(10,52,470,276),M_PURPLE)
        for i,line in enumerate(_lines(row["title"],19,432,3,"bold")):
            draw_text(d,(20,70+i*21),line,19,M_TXT,"bold","lm")
        text(d,20,137,hhmm(row["start"])+" – "+hhmm(row["stop"]),428,15,M_TXT_SUB)
        value=rating_text(row)
        text(d,20,161,value or "Hodnotenie nedostupné",425,14,M_AMBER if value else M_TXT_SUB)
        link=(row.get("rating") or {}).get("url") or row.get("csfd") or data["guide"]
        qr(canvas,link,24,176,88)
        label=(row.get("rating") or {}).get("source","ČSFD – vyhľadať" if row.get("csfd") else "CANAL+ / Skylink")
        text(d,126,207,label,320,15,M_MINT)
        text(d,126,229,"Otvoriť v telefóne",320,13,M_TXT_SUB)
        draw_modern_dock(canvas,VIEW_TV,auto,hits,"Späť","tv_select",M_MINT)
        return
    for i,grp in enumerate(groups):
        x=6+94*i
        button(canvas,hits,(x,5,x+90,40),grp["label"],"tv_group",i,M_PURPLE,i==group)
    total=max(1,(len(rows)+7)//8)
    page=min(page,total-1)
    count=sum(bool(r["title"]) for r in rows)
    # Source/freshness shown without pretending that listings confirm the user's package.
    label="Teraz · CANAL+ / Skylink" if data["at"] else "Čakám na TV program…"
    text(d,9,51,label,275,13,M_MINT,"bold")
    if data["error"]:
        text(d,470,51,"Zdroj nedostupný",176,11,M_AMBER,"semibold","rm")
    elif data["at"]:
        text(d,470,51,f"EPG {hhmm(data['at'])} · {count}/{len(rows)}",190,11,M_TXT_SUB,"medium","rm")
    for idx,row in enumerate(rows[page*8:page*8+8]):
        x=7+(idx%2)*236;y=61+(idx//2)*47
        if not row["title"]:
            card(canvas,(x,y,x+230,y+44),M_TXT_SUB)
            text(d,x+7,y+11,row["channel"],216,11,M_TXT_SUB)
            text(d,x+7,y+29,"Program nedostupný",216,12,M_TXT_SUB)
            continue
        card(canvas,(x,y,x+230,y+44),M_PURPLE)
        r=rating_text(row)
        text(d,x+7,y+10,row["channel"],143 if r else 216,11,M_PURPLE,"bold")
        if r:
            text(d,x+223,y+10,r,90,10,M_AMBER,"semibold","rm")
        # Show title first; a second detail line can be opened by tapping this station.
        text(d,x+7,y+25,row["title"],216,12,M_TXT,"semibold")
        progress=max(0,min(1,(now-row["start"])/(row["stop"]-row["start"])))
        d.rounded_rectangle((x+7,y+37,x+222,y+39),radius=1,fill=(60,66,79))
        if progress>0:d.rounded_rectangle((x+7,y+37,x+7+int(215*progress),y+39),radius=1,fill=M_MINT)
        hits.append(HitZone(x,y,x+230,y+44,"tv_select",row["id"]))
    if total>1:
        button(canvas,hits,(7,253,59,281),"‹","tv_page",-1,M_PURPLE)
        button(canvas,hits,(421,253,473,281),"›","tv_page",1,M_PURPLE)
        text(d,240,267,f"EPGShare01 · {page+1}/{total} · balík neoverený",350,11,M_TXT_SUB,"medium","mm")
    else:
        text(d,240,267,"EPGShare01 · ponuka podľa tvojho balíka",456,11,M_TXT_SUB,"medium","mm")
    draw_modern_dock(canvas,VIEW_TV,auto,hits)
