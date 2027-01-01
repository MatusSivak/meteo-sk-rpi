"""Small touch-first warehouse; original vector-like shapes, no image dependencies."""
from PIL import ImageDraw
from ...constants import VIEW_SOKOBAN
from ..theme import (HitZone, M_TXT, M_TXT_SUB, M_MINT, M_AMBER, M_ACCENT, M_CORAL,
                     draw_text, draw_glass_surface, draw_modern_dock, make_ambient_bg)
from .media_view import _lines

X,Y,TILE=10,8,38
def button(canvas,hits,p,box,label,kind,value=None,enabled=True):
    color=M_MINT if enabled else M_TXT_SUB
    draw_glass_surface(canvas,box,radius=9,fill=(*color,23 if enabled else 8),border=(*color,65 if enabled else 18),shadow=False)
    x,y,x1,y1=box
    draw_text(ImageDraw.Draw(canvas),((x+x1)//2,(y+y1)//2),label,13,color,"semibold","mm")
    if enabled:hits.append(HitZone(*box,"sokoban",(kind,value,p["id"],p["revision"])))

def render_sokoban(canvas,s,hits):
    canvas.paste(make_ambient_bg("sokoban",base=(11,17,26),glows=((65,70,200,(37,93,89),80),(450,230,200,(114,77,32),48))))
    d=ImageDraw.Draw(canvas)
    with s.lock:
        p=s.sokoban.snapshot();auto=s.auto_cycle
    d.rounded_rectangle((X-3,Y-3,X+7*TILE+2,Y+7*TILE+2),radius=8,fill=(9,14,22),outline=(67,92,104),width=2)
    for i in range(49):
        row,col=divmod(i,7);x=X+col*TILE;y=Y+row*TILE
        box=(x+1,y+1,x+TILE-2,y+TILE-2)
        if i in p["walls"]:
            d.rounded_rectangle(box,radius=4,fill=(47,65,81),outline=(65,86,103))
            d.line((x+4,y+12,x+TILE-5,y+12),fill=(34,50,65),width=2)
            d.line((x+4,y+23,x+TILE-5,y+23),fill=(34,50,65),width=2)
            d.line((x+19,y+3,x+19,y+12),fill=(34,50,65),width=2)
            d.line((x+12,y+13,x+12,y+23),fill=(34,50,65),width=2)
            continue
        d.rounded_rectangle(box,radius=4,fill=(24,40,47) if (row+col)%2 else (30,49,53))
        if i in p["goals"]:
            d.ellipse((x+3,y+3,x+34,y+34),outline=(76,200,146),width=3)
            d.ellipse((x+15,y+15,x+22,y+22),fill=(76,200,146))
        if i in p["boxes"]:
            on=i in p["goals"];fill=(53,137,104) if on else (186,125,65)
            edge=(127,238,172) if on else (242,194,115)
            d.rounded_rectangle((x+4,y+5,x+33,y+34),radius=5,fill=(14,24,28))
            d.rounded_rectangle((x+4,y+3,x+33,y+32),radius=4,fill=fill,outline=edge,width=2)
            d.rectangle((x+8,y+7,x+29,y+28),outline=edge,width=1)
            d.line((x+9,y+8,x+28,y+27),fill=edge,width=2)
            d.line((x+28,y+8,x+9,y+27),fill=edge,width=2)
            if on:
                d.line([(x+12,y+18),(x+17,y+23),(x+26,y+12)],fill=(232,255,225),width=3)
        if i==p["player"]:
            d.ellipse((x+8,y+9,x+29,y+31),fill=(12,23,34))
            d.ellipse((x+8,y+6,x+29,y+28),fill=(67,163,221),outline=(170,230,255),width=2)
            d.ellipse((x+14,y+10,x+23,y+19),fill=(220,244,255))
            d.arc((x+13,y+17,x+24,y+25),180,360,fill=(220,244,255),width=2)
        if not p["done"]:
            hits.append(HitZone(x,y,x+TILE-1,y+TILE-1,"sokoban",("cell",i,p["id"],p["revision"])))
    x=289
    def text(y,msg,size=13,color=M_TXT,weight="semibold"):
        draw_text(d,(x,y),_lines(str(msg),size,180,1,weight)[0],size,color,weight,"lm")
    text(18,"Sokoban · úloha dňa",16,M_TXT,"bold")
    text(40,p["difficulty"]+" • "+p["id"][8:10]+"."+p["id"][5:7]+".",12,M_TXT_SUB)
    text(68,f"{p['moves']} ťahov",25,M_MINT,"bold")
    text(89,f"Minimum {p['optimal']} · Debny {p['placed']}/{p['total']}",12,M_TXT_SUB)
    text(111,"Vyriešené!" if p["done"] else f"Rekord: {p['best'] if p['best'] is not None else '—'}",15,M_AMBER if p["done"] else M_TXT)
    text(130,f"Séria {p['streak']} dní · Celkom {p['solved']}",12,M_TXT_SUB)
    for yy,line in enumerate(_lines("Úložisko nedostupné" if p["storage_error"] else p["message"],12,180,2,"medium")):
        text(150+yy*14,line,12,M_CORAL if p["storage_error"] else M_TXT_SUB,"medium")
    # Large directional targets; tapping the room also walks or pushes.
    button(canvas,hits,p,(352,180,409,222),"↑","move","u",not p["done"])
    button(canvas,hits,p,(290,227,345,270),"←","move","l",not p["done"])
    button(canvas,hits,p,(352,227,409,270),"↓","move","d",not p["done"])
    button(canvas,hits,p,(416,227,471,270),"→","move","r",not p["done"])
    button(canvas,hits,p,(290,180,345,222),"Späť","undo",enabled=p["undo"])
    button(canvas,hits,p,(416,180,471,222),"Znova","reset")
    draw_modern_dock(canvas,VIEW_SOKOBAN,auto,hits)
