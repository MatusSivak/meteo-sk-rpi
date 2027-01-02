"""Small-screen BoardGameGeek ranking and detail, with explicit provenance."""
from __future__ import annotations

import datetime as dt
from functools import lru_cache
from PIL import Image,ImageDraw,ImageOps
import qrcode

from ...constants import VIEW_BGG
from ...services.boardgames import BEST_URL,HOT_URL,game_url
from ..theme import (HitZone, M_TXT, M_TXT_SUB, M_MINT, M_AMBER, M_PURPLE, M_ACCENT,
                     draw_text, draw_glass_surface, draw_modern_dock, make_ambient_bg)
from .media_view import _lines

def text(d,x,y,value,width,size=14,color=M_TXT,weight="semibold",anchor="lm"):
    draw_text(d,(x,y),_lines(str(value),size,width,1,weight)[0],size,color,weight,anchor)

def card(im,box,color=M_PURPLE,active=False):
    draw_glass_surface(im,box,radius=12,fill=(*color,35 if active else 18),
                       border=(*color,100 if active else 44),shadow=False)

def button(im,hits,box,label,action,payload=None,color=M_PURPLE,active=False):
    card(im,box,color,active)
    x0,y0,x1,y1=box
    draw_text(ImageDraw.Draw(im),((x0+x1)//2,(y0+y1)//2),label,13,color if active else M_TXT,"semibold","mm")
    hits.append(HitZone(x0,max(0,y0-2),x1,y1+2,action,payload))

@lru_cache(maxsize=32)
def qr_image(url,size):
    # qrcode is already required by the existing dashboard.
    code=qrcode.QRCode(box_size=1,border=4);code.add_data(url);code.make(fit=True)
    raw=code.make_image(fill_color="black",back_color="white").convert("RGB")
    scale=max(1,size//raw.width);pixels=raw.resize((raw.width*scale,raw.height*scale),Image.Resampling.NEAREST)
    result=Image.new("RGB",(size,size),"white");result.paste(pixels,((size-pixels.width)//2,(size-pixels.height)//2))
    return result

def qr(im,url,x,y,size):
    im.paste(qr_image(url,size),(x,y))

def art(im,g,covers,box,color):
    x,y,x1,y1=box;w,h=x1-x,y1-y
    card(im,box,color)
    cover=covers.get(g.id)
    if cover is not None:
        pic=ImageOps.contain(cover,(w-4,h-4),Image.Resampling.LANCZOS)
        im.paste(pic,(x+(w-pic.width)//2,y+(h-pic.height)//2))
    else:
        d=ImageDraw.Draw(im);cx=(x+x1)//2;cy=(y+y1)//2;r=min(w,h)//4
        d.rounded_rectangle((cx-r,cy-r,cx+r,cy+r),radius=4,outline=color,width=2)
        for dx,dy in ((-1,-1),(0,0),(1,1)):
            px=cx+dx*r//2;py=cy+dy*r//2
            d.ellipse((px-1,py-1,px+1,py+1),fill=color)

def age(stamp):
    return dt.datetime.fromtimestamp(stamp).strftime("%d.%m. %H:%M") if stamp else "bez importu"

def render_boardgames(canvas,s,hits):
    canvas.paste(make_ambient_bg("boardgames",base=(12,15,28),glows=((65,70,200,(85,45,138),76),(420,240,240,(26,95,118),64))))
    d=ImageDraw.Draw(canvas)
    with s.lock:
        tab=s.bgg_tab;ids=list(s.bgg_lists[tab]);games=dict(s.bgg_games);covers=dict(s.bgg_covers)
        selected=s.bgg_selected;page=s.bgg_page;status=s.bgg_status;configured=s.bgg_configured
        at=s.bgg_at if tab==0 else s.bgg_imported_at;detail_page=s.bgg_detail_page;demo=s.demo;hot_manual=s.bgg_hot_manual
        cycle=s.auto_cycle;source_qr=s.bgg_source_qr
    color=M_AMBER if tab==0 else M_MINT
    if selected in games and selected in ids:
        g=games[selected]
        button(canvas,hits,(8,6,91,47),"‹ Zoznam","bgg_back",color=color)
        for i,line in enumerate(_lines(g.title,17,290,2,"bold")):
            draw_text(d,(108,17+18*i),line,17,M_TXT,"bold","lm")
        desc_lines=_lines(g.description,13,426,100,"medium") if g.description else []
        desc_pages=max(1,(len(desc_lines)+2)//3)
        detail_page%=desc_pages+1
        button(canvas,hits,(410,6,470,47),"BGG","bgg_qr",desc_pages,color,detail_page==desc_pages)
        if detail_page==desc_pages:
            card(canvas,(10,54,470,279),color,True)
            qr(canvas,(HOT_URL if tab==0 else BEST_URL) if demo else game_url(g),20,73,170)
            text(d,203,75,"Ukážka · BGG" if demo else "Vyhľadať v BGG" if g.local_title else "Otvoriť v BGG",255,20,color,"bold")
            text(d,203,102,f"#{ids.index(g.id)+1} v rebríčku",255,13,M_TXT_SUB)
            text(d,203,134,"Kategórie",255,12,color)
            for i,line in enumerate(_lines(" · ".join(g.categories) or "—",13,250,2)):
                text(d,203,153+i*15,line,255,13)
            text(d,203,190,"Mechaniky",255,12,color)
            for i,line in enumerate(_lines(" · ".join(g.mechanisms) or "—",13,250,3)):
                text(d,203,210+i*15,line,255,13)
            button(canvas,hits,(24,250,185,276),"‹ Popis","bgg_qr",0,color)
            draw_modern_dock(canvas,VIEW_BGG,cycle,hits,"Späť","bgg_back",color)
            return
        art(canvas,g,covers,(10,54,143,190),color)
        if g.detailed:
            metrics=(("Hodnotenie",f"{g.rating:.1f}/10" if g.rating else "—"),
                     ("Náročnosť",f"{g.weight:.2f}/5" if g.weight else "—"),
                     ("Hráči",g.players or "—"),("Čas",g.duration or "—"))
            for k,(label,value) in enumerate(metrics):
                x=151+(k%2)*159;y=54+(k//2)*55
                card(canvas,(x,y,x+151,y+51),color if k==0 else M_PURPLE)
                text(d,x+9,y+13,label,130,11,M_TXT_SUB,"medium")
                text(d,x+9,y+35,value,133,19,color if k==0 else M_TXT,"bold")
            text(d,151,177," • ".join(filter(None,[str(g.year or ""),f"{g.age}+" if g.age else "",f"BGG #{g.rank}" if g.rank else ""])),310,13,M_TXT_SUB)
        else:
            text(d,155,83,"Názov z importu" if g.local_title else "Načítavam detail…" if configured else "Základné údaje",310,16,color)
            text(d,155,110,"QR otvorí vyhľadávanie BGG" if g.local_title else status if configured else "QR otvorí detail na BGG",310,13,M_TXT_SUB)
        card(canvas,(10,196,470,279),M_PURPLE)
        if desc_lines:
            for i,line in enumerate(desc_lines[detail_page*3:detail_page*3+3]):
                text(d,20,208+17*i,line,426,13,M_TXT,"medium")
        else:
            text(d,20,222,"Popis zatiaľ nie je dostupný.",430,14,M_TXT_SUB)
        hits.append(HitZone(10,196,470,279,"bgg_detail_page",1))
        text(d,20,269,f"Popis {detail_page+1}/{desc_pages}",160,11,M_TXT_SUB,"medium")
        text(d,458,269,"Ďalšie ›" if detail_page+1<desc_pages else "BGG & QR ›",110,11,color,"semibold","rm")
        draw_modern_dock(canvas,VIEW_BGG,cycle,hits,"Späť","bgg_back",color)
        return
    total=max(1,(len(ids)+3)//4);page%=total
    button(canvas,hits,(10,6,167,47),"Hotness","bgg_tab",0,M_AMBER,tab==0)
    button(canvas,hits,(173,6,330,47),"Bestsellers","bgg_tab",1,M_MINT,tab==1)
    if total>1:
        button(canvas,hits,(336,6,380,47),"‹","bgg_page",-1,color)
        text(d,402,26,f"{page+1}/{total}",42,12,M_TXT_SUB,"medium","mm")
        button(canvas,hits,(426,6,470,47),"›","bgg_page",1,color)
    else:
        text(d,463,26,"BGG",90,13,M_TXT_SUB,"bold","rm")
    if not ids or source_qr:
        card(canvas,(10,58,470,258),color,True)
        qr(canvas,HOT_URL if tab==0 else BEST_URL,24,76,166)
        text(d,205,82,"Živý rebríček BGG",250,18,color,"bold")
        text(d,205,108,"Hotness" if tab==0 else "Bestsellers",250,16,M_TXT,"bold")
        text(d,205,132,"Otvor cez QR v prehliadači",250,13,M_TXT_SUB)
        if tab==0 and configured:
            text(d,205,157,status,250,12,M_AMBER,"medium")
        else:
            text(d,205,157,"Automatický zdroj nie je dostupný.",250,12,M_TXT_SUB,"medium")
            if tab==0:
                text(d,205,175,"BGG vyžaduje schválený token.",250,12,M_TXT_SUB,"medium")
            else:
                text(d,205,175,"BGG API neponúka Bestsellers.",250,12,M_TXT_SUB,"medium")
        text(d,205,222,"Originál bez potreby importu",250,12,color)
        if ids:
            draw_modern_dock(canvas,VIEW_BGG,cycle,hits,"Späť","bgg_source",color)
        else:
            draw_modern_dock(canvas,VIEW_BGG,cycle,hits)
        return
    # Cover-first ranking cards with the exact source position, as on the
    # BGG chart. The four-entry page contract and details are unchanged.
    for i,ident in enumerate(ids[page*4:page*4+4]):
        g=games.get(ident)
        if not g:continue
        x=10+(i%2)*233;y=53+(i//2)*103
        card(canvas,(x,y,x+226,y+98),color,page==0 and i==0)
        art(canvas,g,covers,(x+7,y+24,x+75,y+91),color)
        text(d,x+8,y+13,f"#{page*4+i+1}",68,13,color,"bold")
        for k,line in enumerate(_lines(g.title,14,140,3,"bold")):
            text(d,x+84,y+13+15*k,line,139,14,M_TXT,"bold")
        meta=" · ".join(filter(None,[str(g.year or ""),f"{g.players} hráči" if g.players else ""]))
        if meta:text(d,x+84,y+62,meta,139,11,M_TXT_SUB,"medium")
        if g.duration:text(d,x+84,y+76,g.duration,139,11,M_TXT_SUB,"medium")
        if g.rating:text(d,x+216,y+88,f"★ {g.rating:.1f}",112,12,color,"bold","rm")
        else:text(d,x+216,y+88,"Detail ›",105,11,M_TXT_SUB,"medium","rm")
        hits.append(HitZone(x,y,x+226,y+98,"bgg_open",ident))
    src="Ukážka" if demo else "Uložený rebríček · "+age(at) if tab or hot_manual else "BGG XML · "+(age(at) if at else "bez dát")
    text(d,12,270,src,300,12,color,"medium")
    if not demo and configured and (status!="OK" and tab==0):
        text(d,468,270,status,154,10,M_AMBER,"medium","rm")
    draw_modern_dock(canvas,VIEW_BGG,cycle,hits,"BGG QR","bgg_source",color)
