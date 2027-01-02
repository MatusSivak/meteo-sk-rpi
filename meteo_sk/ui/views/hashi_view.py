"""Touch-first daily Bridges for the 480×320 display."""
from PIL import ImageDraw
from ...constants import VIEW_HASHI
from ..theme import (HitZone, M_TXT, M_TXT_SUB, M_MINT, M_AMBER, M_ACCENT, M_CORAL,
                     draw_text, draw_glass_surface, draw_modern_dock, make_ambient_bg)
from .media_view import _lines

ORIGIN_X, ORIGIN_Y, STEP = 28, 27, 36


def pos(cell,size=7):
    row,col=divmod(cell,size)
    return ORIGIN_X+col*STEP,ORIGIN_Y+row*STEP


def render_hashi(canvas,state,hits):
    canvas.paste(make_ambient_bg('hashi',base=(11,17,26),glows=((65,70,200,(33,88,91),90),(450,230,200,(92,73,42),40))))
    d=ImageDraw.Draw(canvas)
    with state.lock:
        p=state.hashi.snapshot();auto=state.auto_cycle
    d.rounded_rectangle((7,5,270,268),radius=8,fill=(16,36,49),outline=(67,99,120),width=2)
    for i in range(p['size']**2):
        x,y=pos(i,p['size']);d.ellipse((x-1,y-1,x+1,y+1),fill=(43,69,82))
    for bridge in p['bridges']:
        x,y=pos(bridge['a'],p['size']);u,v=pos(bridge['b'],p['size'])
        for off in ((-3,3) if bridge['count']==2 else (0,)):
            d.line((x+(off if x==u else 0),y+(off if y==v else 0),u+(off if x==u else 0),v+(off if y==v else 0)),fill=M_MINT,width=3)
    for island in p['islands']:
        cell=island['cell'];x,y=pos(cell,p['size']);done=island['current']==island['target'];selected=p['selected']==cell
        if selected:
            d.ellipse((x-18,y-18,x+18,y+18),outline=M_AMBER,width=2)
        d.ellipse((x-15,y-15,x+15,y+15),fill=(40,100,88) if done else (30,63,79),
                  outline=M_MINT if done else (105,161,182),width=2)
        draw_text(d,(x,y),str(island['target']),17,M_TXT,'bold','mm')
        if not p['done']:
            hits.append(HitZone(x-17,y-17,x+17,y+17,'hashi',('island',cell,p['id'],p['revision'])))
    def text(y,msg,size=13,color=M_TXT,weight='semibold'):
        draw_text(d,(288,y),_lines(str(msg),size,183,1,weight)[0],size,color,weight,'lm')
    text(18,'Hashi · úloha dňa',18,M_TXT,'bold')
    text(40,p['difficulty']+' · '+p['id'][8:10]+'.'+p['id'][5:7]+'.',12,M_TXT_SUB)
    text(69,f"{p['bridge_count']} mostov",24,M_MINT,'bold')
    text(91,f"Ostrovy {p['placed']}/{p['total']} · Ťahy: {p['moves']}",12,M_TXT_SUB)
    text(112,'Vyriešené!' if p['done'] else f"Rekord: {p['best'] if p['best'] is not None else '—'}",15,M_AMBER if p['done'] else M_TXT)
    text(130,f"Séria {p['streak']} dní · Celkom {p['solved']}",12,M_TXT_SUB)
    text(151,'Číslo = počet mostov.',13,M_TXT)
    text(168,'Spoj všetky ostrovy.',13,M_TXT)
    text(185,'Mosty sa nesmú krížiť.',12,M_TXT_SUB)
    msg='Úložisko nedostupné' if p['storage_error'] else p['message']
    for i,line in enumerate(_lines(msg,11,183,2,'medium')):
        text(204+i*12,line,11,M_CORAL if p['storage_error'] else M_TXT_SUB,'medium')
    for box,label,kind,enabled in (((288,233,373,271),'‹ Späť','undo',p['undo']),((381,233,472,271),'Znova','reset',True)):
        color=M_MINT if enabled else M_TXT_SUB
        draw_glass_surface(canvas,box,radius=9,fill=(*color,23 if enabled else 8),border=(*color,65 if enabled else 18),shadow=False)
        x,y,u,v=box;draw_text(ImageDraw.Draw(canvas),((x+u)//2,(y+v)//2),label,13,color,'semibold','mm')
        if enabled:hits.append(HitZone(*box,'hashi',(kind,None,p['id'],p['revision'])))
    draw_modern_dock(canvas,VIEW_HASHI,auto,hits)
