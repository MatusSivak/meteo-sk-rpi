"""Selected aircraft photos from Wikimedia Commons, with explicit licence and source.

Photo lookups are on demand. No positions, callsigns or private location data are
sent; only registration or a known civil aircraft type is used for a search.
"""
from __future__ import annotations

from dataclasses import dataclass
from hashlib import sha256
from html.parser import HTMLParser
from io import BytesIO
import json
import re
import time
from urllib.parse import quote, urlencode, urlsplit
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPRedirectHandler, Request
from PIL import Image, ImageOps

API="https://commons.wikimedia.org/w/api.php"
UA="MeteoSK personal dashboard/8.0 (github.com/MatusSivak/meteo-sk-rpi)"
HOSTS={"commons.wikimedia.org","upload.wikimedia.org","thumb.wikimedia.org"}
# ICAO designators used by ADS-B. Names are intentionally specific variants.
TYPES={
    "A318":"Airbus A318","A319":"Airbus A319","A19N":"Airbus A319neo",
    "A320":"Airbus A320","A20N":"Airbus A320neo","A321":"Airbus A321","A21N":"Airbus A321neo",
    "A332":"Airbus A330-200","A333":"Airbus A330-300","A338":"Airbus A330-800","A339":"Airbus A330-900",
    "A343":"Airbus A340-300","A346":"Airbus A340-600","A359":"Airbus A350-900","A35K":"Airbus A350-1000","A388":"Airbus A380",
    "BCS1":"Airbus A220-100","BCS3":"Airbus A220-300",
    "B733":"Boeing 737-300","B734":"Boeing 737-400","B735":"Boeing 737-500","B736":"Boeing 737-600",
    "B737":"Boeing 737-700","B738":"Boeing 737-800","B739":"Boeing 737-900","B37M":"Boeing 737 MAX 7",
    "B38M":"Boeing 737 MAX 8","B39M":"Boeing 737 MAX 9","B3XM":"Boeing 737 MAX 10",
    "B744":"Boeing 747-400","B748":"Boeing 747-8","B752":"Boeing 757-200","B753":"Boeing 757-300",
    "B762":"Boeing 767-200","B763":"Boeing 767-300","B764":"Boeing 767-400","B772":"Boeing 777-200",
    "B77L":"Boeing 777-200LR","B773":"Boeing 777-300","B77W":"Boeing 777-300ER","B77F":"Boeing 777F",
    "B788":"Boeing 787-8","B789":"Boeing 787-9","B78X":"Boeing 787-10",
    "E170":"Embraer 170","E175":"Embraer 175","E190":"Embraer 190","E195":"Embraer 195",
    "E290":"Embraer E190-E2","E295":"Embraer E195-E2",
    "CRJ2":"CRJ200","CRJ7":"CRJ700","CRJ9":"CRJ900","CRJX":"CRJ1000",
    "AT43":"ATR 42-300","AT45":"ATR 42-500","AT46":"ATR 42-600","AT72":"ATR 72","AT75":"ATR 72-500","AT76":"ATR 72-600",
    "DH8D":"Dash 8 Q400","C172":"Cessna 172","C152":"Cessna 152","C182":"Cessna 182","C208":"Cessna 208 Caravan",
    "PA28":"Piper PA-28","SR22":"Cirrus SR22","PC12":"Pilatus PC-12","PC24":"Pilatus PC-24",
    "H135":"Airbus H135","H145":"Airbus H145","R44":"Robinson R44","R22":"Robinson R22",
    "FA7X":"Dassault Falcon 7X","FA8X":"Dassault Falcon 8X","GLF5":"Gulfstream G550","GLF6":"Gulfstream G650",
}
MAX_CACHE=32
MAX_QUEUE=6
SUCCESS_TTL=12*3600
MISS_TTL=600
MAX_FILE=1_000_000


@dataclass
class Photo:
    key:str
    status:str
    at:float
    label:str=""
    artist:str=""
    licence:str=""
    licence_url:str=""
    source:str=""
    title:str=""
    raw:bytes=b""
    image:Image.Image|None=None


class _Text(HTMLParser):
    def __init__(self):super().__init__(convert_charrefs=True);self.parts=[]
    def handle_data(self,data):self.parts.append(data)


def plain(value):
    p=_Text()
    if not isinstance(value,str):return ""
    try:p.feed(value[:2000])
    except ValueError:return ""
    return " ".join(" ".join(p.parts).split())


def allowed_url(value,hosts=HOSTS):
    try:
        u=urlsplit(value)
        return bool(u.scheme=="https" and u.hostname in hosts and not u.username and not u.password and u.port in (None,443))
    except (ValueError,TypeError):return False


class _Redirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not allowed_url(newurl):return None
        return super().redirect_request(req,fp,code,msg,headers,newurl)


_opener=build_opener(_Redirect())


def _bytes(url,limit,accept):
    if not allowed_url(url):raise ValueError("Unexpected photo URL")
    with _opener.open(Request(url,headers={"User-Agent":UA,"Accept":accept}),timeout=8) as response:
        if not allowed_url(response.geturl()):raise ValueError("Unexpected photo source")
        data=response.read(limit+1)
    if len(data)>limit:raise ValueError("Photo response too large")
    return data


def registration(value):
    value=str(value or "").strip().upper()
    return value if re.fullmatch(r"[A-Z0-9]{1,6}(?:-[A-Z0-9]{1,6})?",value) and len(value)>=3 else ""


def photo_key(plane):
    reg=registration(plane.registration)
    typ=plane.aircraft_type if plane.aircraft_type in TYPES else ""
    if not reg and not typ:return ""
    return sha256((reg+"|"+typ).encode()).hexdigest()[:20]


def _word(text,value):
    return bool(re.search(r"(?<![A-Z0-9-])"+re.escape(value.upper())+r"(?![A-Z0-9-])",text.upper()))


def _type_match(title,name):
    # A model title uses assorted separators (A321neo, A321-neo, 737 MAX 8).
    # Normalize separators, retain variant numbers and require a complete word.
    norm=lambda x:re.sub(r"[^A-Z0-9]","",x.upper())
    target=norm(name);actual=norm(title)
    if target in {"AIRBUSA318","AIRBUSA319","AIRBUSA320","AIRBUSA321"} and target+"NEO" in actual:return False
    if target=="BOEING777300" and target+"ER" in actual:return False
    return target in actual


def _license(meta):
    name=plain(meta.get("LicenseShortName",{}).get("value",""))
    raw=meta.get("LicenseUrl",{}).get("value","")
    # Prefer those with a clear, directly linkable licence. Never rely on
    # a free-form HTML copyright assertion without a recognizable licence.
    m=re.fullmatch(r"CC BY(-SA)? ([1-4]\.0)(?: (?:International|Unported|Generic))?",name)
    if m:
        expected=f"/licenses/{'by-sa' if m[1] else 'by'}/{m[2]}/"
        try:
            u=urlsplit(raw)
            if u.hostname=="creativecommons.org" and u.scheme in ("http","https") and u.path.rstrip("/")==expected.rstrip("/"):
                return "CC BY"+("-SA" if m[1] else "")+" "+m[2],"https://creativecommons.org"+expected
        except ValueError:pass
    if name in ("CC0","CC0 1.0"):
        return "CC0 1.0","https://creativecommons.org/publicdomain/zero/1.0/"
    if name in ("Public domain","PD"):
        return "Public domain","https://commons.wikimedia.org/wiki/Help:Public_domain"
    return None


def _candidates(obj,reg,model,exact):
    pages=obj.get("query",{}).get("pages",[])
    if isinstance(pages,dict):pages=list(pages.values())
    if not isinstance(pages,list):return
    for p in sorted(pages,key=lambda x:x.get("index",999) if isinstance(x,dict) else 999):
        if not isinstance(p,dict):continue
        title=p.get("title","")
        if not isinstance(title,str) or not re.fullmatch(r"File:.+\.(?:jpe?g|png)",title,re.I):continue
        if re.search(r"\b(?:cockpit|cabin|interior|engine|diagram|model aircraft|simulator|drawing|logo|seat|winglet)\b",title,re.I):continue
        if exact and not _word(title,reg):continue
        if model and not _type_match(title,model):continue
        info=(p.get("imageinfo") or [{}])[0]
        if not isinstance(info,dict):continue
        if info.get("mime") not in ("image/jpeg","image/png"):continue
        meta=info.get("extmetadata") or {}
        if not isinstance(meta,dict):continue
        licence=_license(meta)
        artist=plain(meta.get("Attribution",{}).get("value","")) or plain(meta.get("Artist",{}).get("value",""))
        if not licence or not artist or len(artist)>180:continue
        thumb=info.get("thumburl","")
        if not allowed_url(thumb,{"upload.wikimedia.org","thumb.wikimedia.org"}):continue
        source="https://commons.wikimedia.org/wiki/"+quote(title.replace(" ","_"),safe=":()")
        yield thumb,artist,licence[0],licence[1],source,title[5:]


def _search(phrase):
    params=dict(action="query",generator="search",gsrsearch=f'intitle:"{phrase}" filetype:bitmap',
        gsrnamespace=6,gsrlimit=8,prop="imageinfo",iiprop="url|extmetadata|mime",iiurlwidth=400,
        iiextmetadatafilter="Artist|Attribution|LicenseShortName|LicenseUrl",format="json",formatversion=2)
    return json.loads(_bytes(API+"?"+urlencode(params),512000,"application/json"))


def lookup(plane,key,now):
    reg=registration(plane.registration)
    model=TYPES.get(plane.aircraft_type,"")
    # Actual registration in title, plus known type if available. A reused
    # registration is not proof of serial identity, so label "Registrácia".
    for phrase,exact in ((reg,True),(model,False)):
        if not phrase:continue
        obj=_search(phrase)
        for url,artist,lic,licurl,source,title in _candidates(obj,reg,model,exact):
            try:
                raw=_bytes(url,MAX_FILE,"image/jpeg,image/png")
                with Image.open(BytesIO(raw)) as im:
                    if im.width*im.height>4_000_000 or im.format not in ("JPEG","PNG"):continue
                    pic=ImageOps.contain(im.convert("RGB"),(480,360))
                out=BytesIO();pic.save(out,format="JPEG",quality=85)
                return Photo(key,"ok",now,"Registrácia "+reg if exact else "Ilustračná · "+model,
                             artist,lic,licurl,source,title,out.getvalue(),pic)
            except HTTPError as e:
                if e.code in (403,429):raise
                continue
            except (OSError,ValueError,Image.DecompressionBombError):continue
    return Photo(key,"unavailable",now)


def public(photo):
    if photo is None:return None
    return dict(id=photo.key,status=photo.status,label=photo.label,artist=photo.artist,
                licence=photo.licence,licence_url=photo.licence_url,source=photo.source,title=photo.title)


def request(state,plane,now=None):
    """Caller holds state.lock. Explicit selection only, bounded in RAM."""
    key=photo_key(plane)
    if not key:return False
    now=time.monotonic() if now is None else now
    f=state.flights
    old=f.photos.get(key)
    if old and (old.status=="pending" or now-old.at<(SUCCESS_TTL if old.status=="ok" else MISS_TTL)):return True
    if key in f.photo_queue:return True
    if len(f.photo_queue)>=MAX_QUEUE:return False
    f.photos[key]=Photo(key,"pending",now);f.photo_queue[key]=plane
    while len(f.photos)>MAX_CACHE:
        victims=[p for p in f.photos.values() if p.status!="pending"]
        if not victims:break
        del f.photos[min(victims,key=lambda p:p.at).key]
    state.generation+=1
    return True


def run(state):
    while not state.stop_event.is_set():
        with state.lock:
            f=state.flights
            key,plane=next(iter(f.photo_queue.items()),(None,None))
            if key:f.photo_queue.pop(key,None)
        if not key:
            state.stop_event.wait(.4);continue
        try:photo=lookup(plane,key,time.monotonic())
        except (OSError,ValueError,TypeError,KeyError,AttributeError,IndexError):
            photo=Photo(key,"unavailable",time.monotonic())
        with state.lock:
            f.photos[key]=photo;state.generation+=1
        state.stop_event.wait(2)
