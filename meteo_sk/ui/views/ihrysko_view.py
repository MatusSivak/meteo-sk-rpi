"""iHRYsko new in-stock products on the native 480x320 Pi display."""
from PIL import ImageDraw
from ...constants import VIEW_BGG
from ...services.ihrysko import SOURCE
from .boardgames_view import text,card,button,art,qr,age
from .media_view import _lines
from ..theme import HitZone,M_TXT,M_TXT_SUB,M_MINT,M_AMBER,draw_modern_dock,make_ambient_bg


def render_ihrysko(canvas,s,hits):
    canvas.paste(make_ambient_bg('ihrysko',base=(12,15,28),glows=((65,70,200,(26,95,118),76),(420,240,240,(26,115,72),64))))
    d=ImageDraw.Draw(canvas)
    with s.lock:
        rows=list(s.ihrysko_items);covers=dict(s.ihrysko_covers);page=s.ihrysko_page
        stamp=s.ihrysko_at;status=s.ihrysko_status;show_qr=s.ihrysko_qr;selected=s.ihrysko_selected;cycle=s.auto_cycle
    g=next((x for x in rows if x.id==selected),None)
    if show_qr:
        button(canvas,hits,(8,6,91,47),'‹ Zoznam','ihrysko_back',color=M_MINT)
        text(d,105,24,'Detail v iHRYsku' if g else 'Všetky novinky iHRYsko',355,17,M_TXT,'bold')
        card(canvas,(10,54,470,279),M_MINT,True)
        qr(canvas,g.url if g else SOURCE,24,76,166)
        if g:
            for i,line in enumerate(_lines(g.title,16,246,3,'bold')):text(d,204,81+i*19,line,250,16,M_TXT,'bold')
            text(d,204,151,g.price,250,22,M_AMBER,'bold')
            text(d,204,182,g.stock if status!='Zdroj nedostupný' else 'Pri kontrole: '+g.stock,250,12,M_MINT)
        else:text(d,204,115,'Aktuálny katalóg',250,22,M_TXT,'bold')
        text(d,204,230,'QR otvorí oficiálnu stránku',250,12,M_TXT_SUB)
        draw_modern_dock(canvas,VIEW_BGG,cycle,hits,'Späť','ihrysko_back',M_MINT);return
    text(d,13,18,'iHRYsko · Novinky skladom',319,18,M_TXT,'bold')
    text(d,13,39,'Overené '+age(stamp) if stamp else status,320,11,M_TXT_SUB)
    total=max(1,(len(rows)+3)//4);page%=total
    if total>1:
        button(canvas,hits,(336,6,380,47),'‹','ihrysko_page',-1,M_MINT)
        text(d,402,26,f'{page+1}/{total}',42,12,M_TXT_SUB,'medium','mm')
        button(canvas,hits,(426,6,470,47),'›','ihrysko_page',1,M_MINT)
    for i,g in enumerate(rows[page*4:page*4+4]):
        x=10+(i%2)*233;y=53+(i//2)*103
        card(canvas,(x,y,x+226,y+98),M_MINT)
        art(canvas,g,covers,(x+7,y+7,x+77,y+91),M_MINT)
        for k,line in enumerate(_lines(g.title,14,140,3,'bold')):text(d,x+84,y+13+15*k,line,139,14,M_TXT,'bold')
        text(d,x+84,y+61,g.price,139,18,M_AMBER,'bold')
        text(d,x+84,y+82,g.stock,139,11,M_MINT,'medium')
        hits.append(HitZone(x,y,x+226,y+98,'ihrysko_open',g.id))
    if not rows:
        card(canvas,(10,55,470,253),M_MINT,True)
        qr(canvas,SOURCE,24,72,160)
        text(d,201,100,'Novinky iHRYsko',247,20,M_TXT,'bold')
        text(d,201,132,status if status!='OK' else 'Žiadne overené položky skladom',250,13,M_TXT_SUB)
        text(d,201,180,'QR otvorí aktuálny katalóg',250,12,M_MINT)
    text(d,12,270,'Posledná kontrola · zdroj nedostupný' if status=='Zdroj nedostupný' and stamp else 'Zdroj: ihrysko.sk · Iba prvá strana' if status=='Iba prvá strana' else 'Zdroj: ihrysko.sk · Ceny s DPH',450,11,M_AMBER if status!='OK' and stamp else M_TXT_SUB)
    draw_modern_dock(canvas,VIEW_BGG,cycle,hits,'iHRY QR','ihrysko_qr',M_MINT)
