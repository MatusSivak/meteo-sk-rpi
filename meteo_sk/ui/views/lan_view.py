"""One screen, every retained LAN device; tap for the full details."""
import datetime as dt
import ipaddress
from functools import lru_cache
from PIL import Image,ImageDraw
from ...constants import VIEW_LAN
from ...services.lan import LABELS
from ..theme import (M_TXT,M_TXT_SUB,M_MINT,M_ORANGE,M_CORAL,M_ACCENT,M_TEAL,
                     FONTS,HitZone,draw_text,draw_glass_surface,draw_modern_dock,make_ambient_bg)
from .media_view import _lines

STATUS_COLORS = {"online": M_MINT, "unknown": M_ORANGE, "missing": M_CORAL, "new": M_ACCENT}

def device_color(device):
    return STATUS_COLORS["new" if device["new"] else device["state"]]

def grid_boxes(count, top=4):
    """Fit the entire inventory, maximizing the space for a single text line."""
    if not count:
        return []
    width, height = 472, 280-top
    def score(cols):
        rows = (count+cols-1)//cols
        w,h=width/cols,height/rows
        return (min(w/110,h/20), -(cols*rows-count), -cols)
    cols=max(range(1,min(count,40)+1),key=score)
    rows=(count+cols-1)//cols
    cell_height=min(48,height/rows)
    boxes=[]
    gap=2 if height/rows>=14 else 1
    for i in range(count):
        row,col=divmod(i,cols)
        x0=4+round(col*width/cols);x1=4+round((col+1)*width/cols)-gap-1
        y0=top+round(row*cell_height);y1=top+round((row+1)*cell_height)-gap-1
        boxes.append((x0,y0,x1,y1))
    return boxes

def order_key(r):
    try:
        ip=int(ipaddress.IPv4Address(r["ip"]))
    except ValueError:
        ip=2**32
    return ip,r["id"]

def fit_label(r,width,height):
    label=r["name"] or r["hostname"] or r["ip"]
    max_size=max(6,min(17,height-5))
    # Prefer the full label (especially an IP) over truncating at a fixed size.
    for size in range(max_size,5,-1):
        if FONTS.get(size,"semibold").getlength(label)<=width:
            return label,size
    if not r["name"] and not r["hostname"]:
        # At exceptionally high density show the address suffix; the detail
        # always has the entire address. No device is dropped from the display.
        for short in ("…"+".".join(r["ip"].split(".")[-2:]),"…"+r["ip"].split(".")[-1],r["ip"].split(".")[-1]):
            if FONTS.get(6,"semibold").getlength(short)<=width:
                return short,6
    font=FONTS.get(6,"semibold")
    short=label
    while short and font.getlength(short+"…")>width:
        short=short[:-1]
    return (short+"…" if short and font.getlength(short+"…")<=width else ""),6

@lru_cache(maxsize=8)
def render_grid(items,top):
    """Reuse the raster between scans (especially for large inventories)."""
    overlay=Image.new("RGBA",(480,284),(0,0,0,0))
    draw=ImageDraw.Draw(overlay)
    boxes=grid_boxes(len(items),top)
    for (ident,name,hostname,ip,state,new),b in zip(items,boxes):
        r=dict(name=name,hostname=hostname,ip=ip,state=state,new=new)
        x0,y0,x1,y1=b
        col=device_color(r)
        fill=tuple(round(12+v*.16) for v in col)+(255,)
        radius=min(6,max(1,(y1-y0)//4))
        draw.rounded_rectangle(b,radius=radius,fill=fill,outline=(*col,255),width=1)
        label,size=fit_label(r,x1-x0-5,y1-y0+1)
        if label:
            draw_text(draw,(x0+(x1-x0)//2,y0+(y1-y0)//2),label,size,col,"semibold","mm")
    return overlay,tuple(boxes)

def render_lan(canvas,s,hits):
    canvas.paste(make_ambient_bg("lan",base=(10,18,28),glows=((65,70,200,(36,105,107),75),(450,230,200,(40,75,118),45))))
    d=ImageDraw.Draw(canvas)
    with s.lock:
        p=s.lan.snapshot(include_events=False);auto=s.auto_cycle;selected=s.lan_selected
    def text(x,y,value,size=13,color=M_TXT,w=440,anchor="lm",weight="semibold"):
        draw_text(d,(x,y),_lines(str(value),size,w,1,weight)[0],size,color,weight,anchor)
    def box(b,fill=(20,38,51,220)):
        draw_glass_surface(canvas,b,radius=10,fill=fill,border=(*M_TEAL,65),shadow=False)
    def button(b,label,action,payload=None):
        box(b);text((b[0]+b[2])//2,(b[1]+b[3])//2,label,13,M_TEAL,b[2]-b[0]-8,"mm")
        hits.append(HitZone(*b,action,payload))

    item=next((x for x in p["devices"] if x["id"]==selected),None)
    if item:
        text(12,19,"Sieťový radar",22,w=300)
        button((10,39,92,83),"‹ Späť","lan_back")
        text(105,50,item["name"] or item["hostname"] or item["ip"],17,w=355)
        text(105,72,LABELS[item["state"]]+(" · NOVÉ" if item["new"] else ""),13,device_color(item))
        box((10,92,470,207))
        text(22,108,"IP: "+item["ip"],15)
        text(22,131,"MAC: "+(item["mac"] or "—"),13,M_TXT_SUB)
        text(22,152,"Výrobca: "+(item["vendor"] or "Nezistený"),13,M_TXT_SUB)
        text(22,173,"Odozva: "+(f"{item['ms']:.1f} ms" if item["ms"] is not None else "—"),13)
        text(22,193,"Naposledy: "+(dt.datetime.fromtimestamp(item["last"]).strftime("%d.%m. %H:%M") if item["last"] else "—"),13)
        text(12,225,"Názov, ikona a história v mobilnom portáli.",13,M_TXT_SUB)
    elif p["devices"]:
        # No header, counts, filters, or pagination: the whole content area is
        # dedicated to named devices, with status expressed in four colors.
        rows=sorted(p["devices"],key=order_key)
        warning=p["status"] if p["status"].startswith(("Chyba","Limit")) else ""
        if warning:
            text(6,10,warning,11,M_ORANGE,468)
        items=tuple(tuple(r[k] for k in ("id","name","hostname","ip","state","new")) for r in rows)
        overlay,boxes=render_grid(items,21 if warning else 4)
        canvas.alpha_composite(overlay)
        for r,b in zip(rows,boxes):
            hits.append(HitZone(*b,"lan_detail",r["id"]))
    else:
        text(240,118,"Radar je vypnutý" if not p["enabled"] else p["status"],16,M_TXT,455,"mm")
        if not p["enabled"]:
            text(240,147,"Zapni ho v mobilnom portáli len vo vlastnej sieti.",13,M_TXT_SUB,455,"mm")
    ctx_label="MERIAM" if p["busy"] else "OBNOV"
    draw_modern_dock(canvas,VIEW_LAN,auto,hits,ctx_label if p["enabled"] else None,"lan_scan" if p["enabled"] else None)
