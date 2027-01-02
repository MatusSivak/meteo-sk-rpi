"""Touch-first 6×6 parking board; original geometric vehicle illustrations."""
from PIL import ImageDraw, ImageColor
from ...constants import VIEW_PARKING
from ..theme import (HitZone,M_TXT,M_TXT_SUB,M_MINT,M_AMBER,M_ACCENT,M_CORAL,
                     draw_text,draw_glass_surface,draw_modern_dock,make_ambient_bg)
from .media_view import _lines

X,Y,TILE=10,8,43


def render_parking(canvas,s,hits):
    canvas.paste(make_ambient_bg("parking",base=(11,17,26),glows=((65,70,200,(37,93,89),80),(450,230,200,(114,77,32),48))))
    d=ImageDraw.Draw(canvas)
    with s.lock:
        p=s.parking.snapshot();auto=s.auto_cycle
    d.rounded_rectangle((X-3,Y-3,X+6*TILE+2,Y+6*TILE+2),radius=8,fill=(9,14,22),outline=(67,92,104),width=2)
    for i in range(36):
        row,col=divmod(i,6);x=X+col*TILE;y=Y+row*TILE
        box=(x+1,y+1,x+TILE-2,y+TILE-2)
        d.rounded_rectangle(box,radius=4,fill=(27,38,48) if (row+col)%2 else (32,45,56))
        if i in p["targets"]:
            d.rounded_rectangle(box,radius=4,outline=M_MINT,width=2)
            d.ellipse((x+18,y+18,x+24,y+24),fill=M_MINT)
        if not p["done"]:
            hits.append(HitZone(x,y,x+TILE-1,y+TILE-1,"parking",("cell",i,p["id"],p["revision"])))
    for car in p["cars"]:
        first,last=car["cells"][0],car["cells"][-1]
        r,c=divmod(first,6);r2,c2=divmod(last,6)
        a,b=X+c*TILE+5,Y+r*TILE+5;rr,bb=X+(c2+1)*TILE-5,Y+(r2+1)*TILE-5
        col=ImageColor.getrgb(car["color"]);edge=tuple(min(255,v+48) for v in col)
        d.rounded_rectangle((a,b+3,rr,bb+3),radius=7,fill=(8,12,18))
        d.rounded_rectangle((a,b,rr,bb),radius=7,fill=col,outline=edge,width=2)
        if car["horizontal"]:
            d.rounded_rectangle((a+9,b+5,a+23,bb-5),radius=3,fill=(24,40,52))
            d.rounded_rectangle((rr-23,b+5,rr-9,bb-5),radius=3,fill=(24,40,52))
            d.line((a+30,b+4,rr-30,b+4),fill=edge,width=2)
        else:
            d.rounded_rectangle((a+5,b+9,rr-5,b+23),radius=3,fill=(24,40,52))
            d.rounded_rectangle((a+5,bb-23,rr-5,bb-9),radius=3,fill=(24,40,52))
            d.line((a+4,b+30,a+4,bb-30),fill=edge,width=2)
        if car["id"]==p["selected"]:
            d.rounded_rectangle((a-2,b-2,rr+2,bb+2),radius=8,outline=M_MINT,width=3)
    # Right-hand green exit remains visible whether the lane is blocked.
    d.rectangle((X+6*TILE-1,Y+2*TILE+5,X+6*TILE+3,Y+3*TILE-5),fill=M_MINT)
    draw_text(d,(X+6*TILE-10,Y+2*TILE+21),"›",20,M_MINT,"bold","mm")
    x=290
    def text(y,msg,size=13,color=M_TXT,weight="semibold"):
        draw_text(d,(x,y),_lines(str(msg),size,183,1,weight)[0],size,color,weight,"lm")
    text(18,"Parkovisko",19,M_TXT,"bold")
    text(40,p["difficulty"]+" • "+p["id"][8:10]+"."+p["id"][5:7]+".",12,M_TXT_SUB)
    text(69,f"{p['moves']} ťahov",26,M_MINT,"bold")
    text(91,f"Minimum {p['optimal']} · Rekord {p['best'] if p['best'] is not None else '—'}",12,M_TXT_SUB)
    text(115,"Vyriešené!" if p["done"] else "Červené auto → východ",14,M_AMBER if p["done"] else M_TXT)
    text(136,f"Séria {p['streak']} dní · Celkom {p['solved']}",12,M_TXT_SUB)
    for j,line in enumerate(_lines("Úložisko nedostupné" if p["storage_error"] else p["message"],12,180,2,"medium")):
        text(161+j*15,line,12,M_CORAL if p["storage_error"] else M_TXT_SUB,"medium")
    def button(box,label,kind,enabled=True):
        color=M_MINT if enabled else M_TXT_SUB
        draw_glass_surface(canvas,box,radius=9,fill=(*color,23 if enabled else 8),border=(*color,65 if enabled else 18),shadow=False)
        x,y,x1,y1=box
        draw_text(ImageDraw.Draw(canvas),((x+x1)//2,(y+y1)//2),label,13,color,"semibold","mm")
        if enabled:hits.append(HitZone(*box,"parking",(kind,None,p["id"],p["revision"])))
    button((290,219,371,267),"‹ Späť","undo",p["undo"])
    button((379,219,471,267),"Znova","reset")
    draw_modern_dock(canvas,VIEW_PARKING,auto,hits)
