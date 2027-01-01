"""A full comic on the Pi, with a paged magnified view and source QR."""
import datetime as dt
import math
from PIL import Image, ImageDraw, ImageOps
from ...constants import VIEW_COMICS, SCREEN_W, SCREEN_H
from ...services.comics import SOURCES
from ..theme import HitZone, M_TXT, M_TXT_SUB, M_CORAL, M_MINT, M_AMBER, draw_text, draw_modern_dock, make_ambient_bg
from .boardgames_view import button, text, qr

def fullscreen_comic(image,page):
    scaled_h=round(image.height*SCREEN_W/image.width)
    if scaled_h<=SCREEN_H:
        # Keep the entire wide strip visible without cutting off panels.
        return ImageOps.contain(image,(SCREEN_W,SCREEN_H),Image.Resampling.LANCZOS),1
    span=scaled_h-SCREEN_H
    count=math.ceil(span/(SCREEN_H-48))+1
    pos=round(span*max(0,min(page,count-1))/max(1,count-1))
    top=pos*image.height/scaled_h
    bottom=(pos+SCREEN_H)*image.height/scaled_h
    return image.transform((SCREEN_W,SCREEN_H),Image.Transform.EXTENT,
                           (0,top,image.width,bottom),Image.Resampling.BICUBIC),count

def render_comics(canvas,s,hits):
    canvas.paste(make_ambient_bg("comics",base=(13,16,27),glows=((140,90,220,(90,49,82),65),(430,250,180,(39,83,99),65))))
    d=ImageDraw.Draw(canvas)
    with s.lock:
        source=s.comic_source;ident=s.comic_id;zoom=s.comic_zoom;show_qr=s.comic_qr;auto=s.auto_cycle
    src=s.comics.snapshot()[source];entries=src["entries"]
    idx=next((i for i,e in enumerate(entries) if e["id"]==ident),0)
    item=entries[idx] if entries else None
    if item and zoom>=0 and not show_qr:
        pic=s.comics.get(item["id"])
        if pic:
            # The entire physical screen belongs to the comic. Tall strips
            # are read at screen width, with overlapping vertical pages.
            canvas.paste((0,0,0,255),(0,0,SCREEN_W,SCREEN_H))
            image=pic[2]
            display,count=fullscreen_comic(image,zoom)
            canvas.paste(display,((SCREEN_W-display.width)//2,(SCREEN_H-display.height)//2))
            hits.append(HitZone(0,0,SCREEN_W,SCREEN_H,"comic_zoom",-1))
            return
        with s.lock:s.comic_zoom=-1
    for i,st in enumerate(SOURCES):
        x=6+94*i
        button(canvas,hits,(x,4,x+90,43),st.short,"comic_source",i,M_CORAL,i==source)
    if item:
        title=item["title"]
        text(d,10,57,title,460,14,M_TXT,"bold")
        date=dt.datetime.fromtimestamp(item["at"]).strftime("%d.%m.%Y")
        text(d,10,74,src["author"]+" · "+date,456,11,M_TXT_SUB)
    else:
        text(d,10,58,src["author"],460,14,M_TXT,"bold")
    if show_qr:
        url=item["url"] if item else src["url"]
        qr(canvas,url,15,91,142)
        text(d,171,119,"Otvoriť originál",294,20,M_CORAL,"bold")
        text(d,171,151,src["name"],294,15)
        text(d,171,178,"Naskenuj telefónom",294,13,M_TXT_SUB)
        text(d,171,202,"Zdroj a plný obrázok",294,13,M_TXT_SUB)
    elif item:
        pic=s.comics.get(item["id"])
        if pic:
            image=pic[2];w,h=460,151
            display=ImageOps.contain(image,(w,h),Image.Resampling.LANCZOS)
            canvas.paste(display,(10+(w-display.width)//2,84+(h-display.height)//2))
            hits.append(HitZone(10,84,470,235,"comic_zoom",0))
            text(d,240,240,"Ťukni na obrázok pre fullscreen",450,11,M_TXT_SUB,anchor="mm")
        else:
            msg="Obrázok nedostupný – otvor originál" if not item["image"] or item["failed"] else "Načítavam obrázok…"
            text(d,240,145,msg,445,15,M_AMBER if item["failed"] else M_TXT_SUB,anchor="mm")
    else:
        text(d,240,143,"Zdroj nedostupný" if src["error"] else "Načítavam denné komiksy…",445,16,M_AMBER if src["error"] else M_TXT_SUB,anchor="mm")
    if idx+1<len(entries):button(canvas,hits,(8,247,90,280),"‹ Starší","comic_select",entries[idx+1]["id"],M_CORAL)
    if idx:button(canvas,hits,(95,247,178,280),"Novší ›","comic_select",entries[idx-1]["id"],M_CORAL)
    text(d,220,263,f"{idx+1}/{len(entries)}" if entries else "–",72,12,M_TXT_SUB,anchor="mm")
    button(canvas,hits,(355,247,472,280),"‹ Komiks" if show_qr else "Originál QR","comic_qr",None,M_MINT)
    if src["error"]: canvas.info["freshness"]={"text":"Zdroj nedostupný","tone":"warning"}
    draw_modern_dock(canvas,VIEW_COMICS,auto,hits,"Obnoviť","comic_refresh",M_CORAL)
