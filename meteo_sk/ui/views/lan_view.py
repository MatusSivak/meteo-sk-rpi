"""Small touch-first view of the local network inventory."""
import datetime as dt
from PIL import ImageDraw
from ...constants import VIEW_LAN
from ...services.lan import LABELS
from ..theme import M_TXT,M_TXT_SUB,M_MINT,M_AMBER,M_ACCENT,M_TEAL,HitZone,draw_text,draw_glass_surface,draw_modern_dock,make_ambient_bg
from .media_view import _lines

def render_lan(canvas,s,hits):
    canvas.paste(make_ambient_bg("lan",base=(10,18,28),glows=((65,70,200,(36,105,107),75),(450,230,200,(40,75,118),45))))
    d=ImageDraw.Draw(canvas)
    with s.lock:
        p=s.lan.snapshot();auto=s.auto_cycle;page=s.lan_page;selected=s.lan_selected
    def text(x,y,value,size=13,color=M_TXT,w=440,anchor="lm",weight="semibold"):
        draw_text(d,(x,y),_lines(str(value),size,w,1,weight)[0],size,color,weight,anchor)
    def box(b,fill=(20,38,51,220)):
        draw_glass_surface(canvas,b,radius=10,fill=fill,border=(*M_TEAL,65),shadow=False)
    def glyph(x,y,kind):
        col=M_TEAL
        d.rounded_rectangle((x-13,y-13,x+13,y+13),radius=6,fill=(27,60,67))
        if kind=="router":
            d.arc((x-9,y-7,x+9,y+10),220,320,fill=col,width=2)
            d.arc((x-5,y-2,x+5,y+7),220,320,fill=col,width=2)
            d.ellipse((x-1,y+4,x+1,y+6),fill=col)
        elif kind=="phone":
            d.rounded_rectangle((x-5,y-9,x+5,y+9),2,outline=col,width=2)
            d.point((x,y+6),fill=col)
        elif kind=="camera":
            d.rectangle((x-8,y-5,x+4,y+5),outline=col,width=2)
            d.line([(x+4,y-2),(x+8,y-6),(x+8,y+6),(x+4,y+2)],fill=col,width=2)
        elif kind=="printer":
            d.rectangle((x-8,y-5,x+8,y+5),outline=col,width=2)
            d.rectangle((x-4,y-9,x+4,y-5),outline=col)
            d.rectangle((x-4,y+1,x+4,y+9),outline=col)
        elif kind in ("computer","tv"):
            d.rectangle((x-9,y-7,x+9,y+4),outline=col,width=2)
            d.line((x,y+4,x,y+8),fill=col,width=2)
            d.line((x-5,y+8,x+5,y+8),fill=col,width=2)
        elif kind=="plug":
            d.rounded_rectangle((x-5,y-2,x+5,y+6),2,outline=col,width=2)
            d.line((x-3,y-2,x-3,y-8),fill=col,width=2)
            d.line((x+3,y-2,x+3,y-8),fill=col,width=2)
        else:
            d.ellipse((x-7,y-7,x+7,y+7),outline=col,width=2)
            d.ellipse((x-2,y-2,x+2,y+2),fill=col)
    def button(b,label,action,payload=None):
        box(b);text((b[0]+b[2])//2,(b[1]+b[3])//2,label,13,M_TEAL,b[2]-b[0]-8,"mm")
        hits.append(HitZone(*b,action,payload))
    text(12,19,"Sieťový radar",22,w=300)
    text(468,19,("CHYBA MERANIA" if p["status"].startswith("Chyba") else "LOKÁLNE" if p["at"] else "NEOVERENÉ"),12,M_AMBER if not p["at"] else M_TEAL,160,"rm")
    item=next((x for x in p["devices"] if x["id"]==selected),None)
    if item:
        button((10,39,92,83),"‹ Späť","lan_back")
        text(105,50,item["name"] or item["hostname"] or item["ip"],17,w=355)
        text(105,72,LABELS[item["state"]]+(" · NOVÉ" if item["new"] else ""),13,M_AMBER if item["new"] else M_MINT)
        box((10,92,470,207))
        text(22,108,"IP: "+item["ip"],15)
        text(22,131,"MAC: "+(item["mac"] or "—"),13,M_TXT_SUB)
        text(22,152,"Výrobca: "+(item["vendor"] or "Nezistený"),13,M_TXT_SUB)
        text(22,173,"Odozva: "+(f"{item['ms']:.1f} ms" if item["ms"] is not None else "—"),13)
        text(22,193,"Naposledy: "+(dt.datetime.fromtimestamp(item["last"]).strftime("%d.%m. %H:%M") if item["last"] else "—"),13)
        text(12,225,"Názov, ikona a história v mobilnom portáli.",13,M_TXT_SUB)
    else:
        for i,(label,n,color) in enumerate((("Online",p["online"],M_MINT),("Neodpovedá",p["missing"],M_AMBER),("Nové",p["new"],M_ACCENT))):
            x=10+i*156;box((x,38,x+148,97))
            text(x+12,55,label,12,color);text(x+12,80,n,24,color)
        if not p["enabled"]:
            text(240,143,"Radar je vypnutý",19,M_TXT,440,"mm")
            text(240,171,"Zapni ho v mobilnom portáli len vo vlastnej sieti.",13,M_TXT_SUB,450,"mm")
        elif not p["devices"]:
            text(240,153,p["status"],14,M_TXT_SUB,440,"mm")
        else:
            pages=max(1,(len(p["devices"])+2)//3);page=min(page,pages-1)
            for i,r in enumerate(p["devices"][page*3:page*3+3]):
                y=103+i*45;box((10,y,470,y+43))
                label=r["name"] or r["hostname"] or r["ip"]
                glyph(29,y+21,r["icon"])
                text(49,y+12,label,14,w=250)
                text(49,y+31,r["ip"]+" · "+(r["vendor"] or r["mac"] or "—"),11,M_TXT_SUB,260)
                text(458,y+21,("NOVÉ · " if r["new"] else "")+LABELS[r["state"]],12,M_MINT if r["state"]=="online" else M_AMBER,155,"rm")
                hits.append(HitZone(10,y,470,y+43,"lan_detail",r["id"]))
            if pages>1:
                button((10,240,64,283),"‹","lan_page",-1)
                button((68,240,122,283),"›","lan_page",1)
                text(132,262,f"{page+1}/{pages} · Neoverené: {p['unknown']}",11,M_TXT_SUB,w=212)
        if p["enabled"]:
            button((350,240,470,283),"Meriam…" if p["busy"] else "Obnoviť","lan_scan")
            if p["at"] and not p["devices"]:
                text(12,262,dt.datetime.fromtimestamp(p["at"]).strftime("%H:%M"),11,M_TXT_SUB)
    draw_modern_dock(canvas,VIEW_LAN,auto,hits)
