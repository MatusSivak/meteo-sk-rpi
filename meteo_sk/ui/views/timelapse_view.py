"""Read-only local status; clips are played/downloaded via the authenticated portal."""
import datetime as dt
from PIL import Image,ImageDraw,ImageOps
from ...constants import VIEW_TIMELAPSE
from ..theme import (M_TXT,M_TXT_SUB,M_MINT,M_ORANGE,M_AMBER,M_ACCENT,
                     draw_text,draw_glass_surface,draw_modern_dock,make_ambient_bg)
from .media_view import _lines

LABEL={"recording":"Nahrávanie","pending":"Čaká na spracovanie","encoding":"Spracúvam","done":"Hotovo","error":"Nedokončené"}

def render_timelapse(canvas,s,hits):
    canvas.paste(make_ambient_bg("timelapse",base=(11,17,26),glows=((65,70,200,(37,93,89),80),(450,230,200,(114,77,32),48))))
    d=ImageDraw.Draw(canvas)
    with s.lock:
        p=s.timelapse.snapshot();auto=s.auto_cycle
    def txt(x,y,text,width=440,size=13,color=M_TXT,weight="semibold",anchor="lm"):
        draw_text(d,(x,y),_lines(str(text),size,width,1,weight)[0],size,color,weight,anchor)
    txt(12,19,"3D Timelapse",270,22,M_TXT,"bold")
    txt(468,19,"AUTO ON" if p["enabled"] else "AUTO OFF",130,13,M_MINT if p["enabled"] else M_AMBER,anchor="rm")
    draw_glass_surface(canvas,(10,37,470,91),radius=12,fill=(16,34,41,220),border=(*M_MINT,80),shadow=False)
    txt(22,52,p["status"],435,15,M_MINT if p["enabled"] else M_AMBER)
    txt(22,74,f"{p['used']/1024**2:.0f} / {p['limit']/1024**2:.0f} MB · {len(p['jobs'])} záznamov · lokálne",435,12,M_TXT_SUB)
    if not p["jobs"]:
        txt(240,150,"Zatiaľ žiadne záznamy",450,18,M_TXT,"bold","mm")
        txt(240,181,"Zapni automatický časozber v mobilnom portáli.",450,13,M_TXT_SUB,"medium","mm")
    for n,j in enumerate(p["jobs"][:3]):
        y=99+n*49
        draw_glass_surface(canvas,(10,y,470,y+45),radius=8,fill=(20,30,44,220),border=(80,100,122,85),shadow=False)
        try:
            with Image.open(s.timelapse.media(j["id"],"poster")) as im:
                thumbnail=ImageOps.fit(im.convert("RGB"),(66,41))
            canvas.paste(thumbnail,(13,y+2))
        except (ValueError,OSError):
            d.rounded_rectangle((13,y+2,79,y+43),radius=5,fill=(39,61,72))
            d.polygon([(37,y+12),(53,y+22),(37,y+32)],fill=M_TXT_SUB)
        txt(88,y+13,j["name"],260,13)
        stamp=dt.datetime.fromtimestamp(j["start"]).strftime("%d.%m. %H:%M")
        resolution=f"{j['width']}×{j['height']}" if j.get("width") and j.get("height") else "—"
        detail=(f"{j['layer_frames']} vrst." if j.get("layer_frames") else f"{j['frames']} sn.")
        length=f" • {j['duration_s']:.0f} s" if j.get("duration_s") else ""
        txt(88,y+33,f"{stamp} • {detail} • {resolution}{length}",285,11,M_TXT_SUB,"medium")
        txt(465,y+23,LABEL.get(j["state"],""),120,11,M_MINT if j["state"]=="done" else M_AMBER,anchor="rm")
    txt(240,265,"Prehrávanie a stiahnutie v mobilnom portáli",460,12,M_TXT_SUB,"medium","mm")
    draw_modern_dock(canvas,VIEW_TIMELAPSE,auto,hits)
