"""Touch-first original 5×5 picture logic for 480×320."""
from PIL import ImageDraw
from ...constants import VIEW_NONOGRAM
from ..theme import (HitZone, M_TXT, M_TXT_SUB, M_MINT, M_AMBER, M_CORAL,
                     draw_text, draw_glass_surface, draw_modern_dock, make_ambient_bg)
from .media_view import _lines

X,Y,TILE=68,66,40


def render_nonogram(canvas,state,hits):
    canvas.paste(make_ambient_bg("nonogram",base=(11,17,26),glows=((65,70,200,(37,93,89),80),(450,230,200,(114,77,32),48))))
    d=ImageDraw.Draw(canvas)
    with state.lock:
        p=state.nonogram.snapshot();auto=state.auto_cycle
    d.rounded_rectangle((7,5,275,272),radius=8,fill=(16,36,49),outline=(67,99,120),width=2)
    draw_text(d,(31,30),"5×5",18,M_TXT_SUB,"bold","mm")
    for row,clue in enumerate(p["rows"]):
        color=M_MINT if p["row_done"][row] else M_TXT
        for i,num in enumerate(reversed(clue)):
            draw_text(d,(56-i*18,Y+row*TILE+TILE//2),str(num),15,color,"bold","mm")
    for col,clue in enumerate(p["cols"]):
        color=M_MINT if p["col_done"][col] else M_TXT
        for i,num in enumerate(reversed(clue)):
            draw_text(d,(X+col*TILE+TILE//2,54-i*18),str(num),15,color,"bold","mm")
    for i,val in enumerate(p["cells"]):
        row,col=divmod(i,5);x=X+col*TILE;y=Y+row*TILE
        box=(x+1,y+1,x+TILE-2,y+TILE-2)
        d.rounded_rectangle(box,radius=4,fill=(77,205,156) if val==1 else (25,47,58),
                            outline=(122,237,190) if val==1 else (62,91,108),width=1)
        if val==2:
            d.line((x+10,y+10,x+TILE-11,y+TILE-11),fill=(124,155,168),width=2)
            d.line((x+TILE-11,y+10,x+10,y+TILE-11),fill=(124,155,168),width=2)
        if not p["done"]:
            hits.append(HitZone(x,y,x+TILE-1,y+TILE-1,"nonogram",("cell",i,p["id"],p["revision"])))
    def text(y,msg,size=13,color=M_TXT,weight="semibold"):
        draw_text(d,(288,y),_lines(str(msg),size,183,1,weight)[0],size,color,weight,"lm")
    text(18,"Nonogram · 5×5",18,M_TXT,"bold")
    text(40,"Denná úloha · "+p["id"][8:10]+"."+p["id"][5:7]+".",12,M_TXT_SUB)
    text(68,f"{p['filled']}/{p['total']} políčok",24,M_MINT,"bold")
    text(91,"Čísla = skupiny políčok.",12,M_TXT)
    text(108,"Medzi nimi je medzera.",12,M_TXT_SUB)
    text(126,"Vyriešené!" if p["done"] else f"Ťahy {p['moves']} · Rekord {p['best'] if p['best'] is not None else '—'}",14,M_AMBER if p["done"] else M_TXT)
    text(146,f"Séria {p['streak']} dní · Celkom {p['solved']}",12,M_TXT_SUB)
    for i,line in enumerate(_lines("Úložisko nedostupné" if p["storage_error"] else p["message"],11,183,2,"medium")):
        text(164+i*12,line,11,M_CORAL if p["storage_error"] else M_TXT_SUB,"medium")
    for box,label,kind,value,enabled,chosen in (
            ((288,190,374,229),"■ Vyfarbi","mode",1,not p["done"],p["mode"]==1),
            ((382,190,472,229),"× Označ","mode",2,not p["done"],p["mode"]==2),
            ((288,233,374,271),"‹ Späť","undo",None,p["undo"],False),
            ((382,233,472,271),"Znova","reset",None,True,False)):
        color=M_MINT if enabled else M_TXT_SUB
        draw_glass_surface(canvas,box,radius=9,fill=(*color,60 if chosen and enabled else 18 if enabled else 8),
                           border=(*color,180 if chosen and enabled else 65 if enabled else 18),shadow=False)
        x,y,u,v=box; draw_text(ImageDraw.Draw(canvas),((x+u)//2,(y+v)//2),label,13,color,"semibold","mm")
        if enabled:hits.append(HitZone(*box,"nonogram",(kind,value,p["id"],p["revision"])))
    draw_modern_dock(canvas,VIEW_NONOGRAM,auto,hits)
