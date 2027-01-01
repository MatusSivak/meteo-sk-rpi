"""Glanceable, touch-first Lichess puzzle board for 480x320."""
from __future__ import annotations
import datetime as dt
from functools import lru_cache
from PIL import Image,ImageDraw,ImageFont
from ...constants import VIEW_CHESS
from ...services.chess_puzzle import notation
from ..theme import (HitZone, M_TXT, M_TXT_SUB, M_MINT, M_AMBER, M_CORAL, M_ACCENT,
                     draw_text, draw_glass_surface, draw_modern_dock, make_ambient_bg)
from .media_view import _lines

GLYPHS={"p":"♟","n":"♞","b":"♝","r":"♜","q":"♛","k":"♚"}
LIGHT=(220,214,188)
DARK=(86,135,125)
BOARD_X,BOARD_Y,SIZE=15,7,33

@lru_cache(maxsize=24)
def piece_icon(piece,size=31):
    # Standard solid chess glyphs with high-contrast white or dark fill.
    img=Image.new("RGBA",(size,size),(0,0,0,0));d=ImageDraw.Draw(img)
    try: font=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",int(size*.93))
    except OSError:
        font=ImageFont.load_default()
        glyph=piece.upper()
    else:glyph=GLYPHS[piece.lower()]
    box=d.textbbox((0,0),glyph,font=font,stroke_width=1)
    fill=(255,250,231) if piece.isupper() else (24,35,43)
    stroke=(50,59,61) if piece.isupper() else (219,231,211)
    d.text(((size-(box[2]-box[0]))/2-box[0],(size-(box[3]-box[1]))/2-box[1]),glyph,font=font,fill=fill,stroke_width=1,stroke_fill=stroke)
    return img


def text(d,x,y,value,width,size=13,color=M_TXT,weight="semibold",anchor="lm"):
    draw_text(d,(x,y),_lines(str(value),size,width,1,weight)[0],size,color,weight,anchor)


def card(im,box,color=M_MINT,active=False):
    draw_glass_surface(im,box,radius=12,fill=(*color,35 if active else 18),
                       border=(*color,100 if active else 44),shadow=False)


def btn(im,hits,box,label,action,value=None,color=M_MINT):
    card(im,box,color)
    x,y,x1,y1=box
    draw_text(ImageDraw.Draw(im),((x+x1)//2,(y+y1)//2),label,13,color,"semibold","mm")
    hits.append(HitZone(*box,"chess",(action,value)))


def render_chess(canvas,s,hits):
    canvas.paste(make_ambient_bg("chess",base=(11,17,26),glows=((65,70,200,(33,100,103),78),(450,230,200,(22,64,100),64))))
    d=ImageDraw.Draw(canvas)
    with s.lock:
        p=s.chess.snapshot();auto=s.auto_cycle;demo=s.demo
    if not p["available"]:
        card(canvas,(18,43,462,241),M_MINT,True)
        canvas.alpha_composite(piece_icon("K",64),(208,59))
        draw_text(d,(240,147),"Šachová úloha dňa",23,M_TXT,"bold","mm")
        text(d,240,181,p["message"],420,15,M_AMBER,"medium","mm")
        text(d,240,212,"Lichess · bez registrácie",420,13,M_TXT_SUB,"medium","mm")
        draw_modern_dock(canvas,VIEW_CHESS,auto,hits)
        return
    white=p["white"];b=p["board"]
    # Solving side is always at the bottom, including puzzles for Black.
    for row in range(8):
        for col in range(8):
            idx=(7-row)*8+col if white else row*8+(7-col)
            x=BOARD_X+col*SIZE;y=BOARD_Y+row*SIZE
            color=LIGHT if (row+col)%2==0 else DARK
            if idx in p["last"]:color=(204,176,77) if (row+col)%2==0 else (161,144,61)
            if idx in p["hint"]:color=(130,211,149)
            if idx==p["wrong"]:color=(207,121,119)
            if idx==p["selected"]:color=(81,178,197)
            d.rectangle((x,y,x+SIZE-1,y+SIZE-1),fill=color)
            if b[idx]:
                canvas.alpha_composite(piece_icon(b[idx]),(x+1,y+1))
            if idx in p["destinations"]:
                if b[idx]:d.rounded_rectangle((x+1,y+1,x+SIZE-2,y+SIZE-2),radius=4,outline=(31,81,75),width=3)
                else:d.ellipse((x+13,y+13,x+20,y+20),fill=(43,93,84))
            hits.append(HitZone(x,y,x+SIZE-1,y+SIZE-1,"chess",("square",idx)))
        rank=str(8-row if white else row+1)
        draw_text(d,(7,BOARD_Y+row*SIZE+SIZE//2),rank,10,M_TXT_SUB,"semibold","mm")
    for col in range(8):
        file="abcdefgh"[col if white else 7-col]
        draw_text(d,(BOARD_X+col*SIZE+SIZE//2,277),file,10,M_TXT_SUB,"semibold","mm")
    x=288
    text(d,x,16,"Úloha dňa",174,16,M_TXT,"bold")
    text(d,x,36,"Hodnotenie · "+str(p["rating"]),174,12,M_TXT_SUB)
    card(canvas,(x,49,470,97),M_MINT if not p["done"] else M_AMBER,True)
    card_color=M_MINT if not p["done"] else M_AMBER
    main="Vyriešené!" if p["done"] and not p["revealed"] else "Riešenie" if p["done"] else ("Biely na ťahu" if white else "Čierny na ťahu")
    text(d,x+9,62,main,162,15,card_color,"bold")
    text(d,x+9,82,f"{p['played']}/{p['total']}  ·  Chyby {p['mistakes']}",162,12,M_TXT_SUB)
    message=p["message"]
    for i,line in enumerate(_lines(message,13,174,2,"semibold")):
        text(d,x,111+i*16,line,174,13,M_CORAL if p["wrong"] is not None else M_TXT)
    if p["promotions"]:
        for i,piece in enumerate(p["promotions"]):
            bx=x+i*45
            card(canvas,(bx,151,bx+42,198),M_ACCENT)
            canvas.alpha_composite(piece_icon(piece.upper() if white else piece,34),(bx+4,157))
            hits.append(HitZone(bx,151,bx+42,198,"chess",("promote",piece)))
    elif not p["done"]:
        btn(canvas,hits,(x,145,470,188),"Nápoveda"+(f" ({p['hints']})" if p["hints"] else ""),"hint",color=M_MINT)
        btn(canvas,hits,(x,194,470,237),"Ukáž ťah","reveal",color=M_AMBER)
    else:
        text(d,x,157,"Nápovedy: "+str(p["hints"]),174,13,M_TXT_SUB)
        text(d,x,180,"Lichess · "+p["id"],174,13,M_TXT_SUB)
        btn(canvas,hits,(x,194,470,237),"Skús znova","reset",color=M_MINT)
    text(d,x,250,"Ukážka" if demo else "Lichess · "+dt.datetime.fromtimestamp(p["at"]).strftime("%d.%m. %H:%M"),174,11,M_TXT_SUB,"medium")
    if p["error"]:text(d,x,269,p["error"],174,10,M_AMBER,"medium")
    else:text(d,x,269,"Úloha ukončená" if p["done"] else "Ťukni figúrku a cieľ",174,11,M_TXT_SUB,"medium")
    draw_modern_dock(canvas,VIEW_CHESS,auto,hits,"Znova","chess_reset",M_ACCENT)
