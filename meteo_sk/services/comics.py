"""Private, read-only RSS reader. Only publisher-supplied images; no scraping."""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
import hashlib
import io
import json
import math
import os
from pathlib import Path
import tempfile
import re
import threading
import time
from urllib.parse import urlparse
from urllib.request import build_opener, HTTPRedirectHandler, Request
import xml.etree.ElementTree as ET

from PIL import Image, ImageOps

@dataclass(frozen=True)
class Source:
    name: str
    short: str
    author: str
    feed: str
    page: str
    images: tuple[str, ...]
    prefix: str = ""

SOURCES = (
    Source("Shooty", "Shooty", "Martin Šútovec · Denník N",
           "https://dennikn.sk/tema/shooty/feed", "https://dennikn.sk/komentare/",
           ("img.dennikn.sk",), "Shooty:"),
    Source("Danglár", "Danglár", "Jozef Gertli · Denník N",
           "https://dennikn.sk/autor/danglar/feed/", "https://dennikn.sk/autor/danglar/",
           ("img.dennikn.sk",), "Danglár:"),
    Source("Cyanide & Happiness", "Explosm", "Cyanide & Happiness · Explosm",
           "https://explosm.net/rss.xml", "https://explosm.net/comics",
           ("static.explosm.net", "files.explosm.net", "cdn.explosm.net")),
    Source("xkcd", "xkcd", "Randall Munroe · CC BY-NC 2.5",
           "https://xkcd.com/rss.xml", "https://xkcd.com/",
           ("imgs.xkcd.com",)),
    Source("SMBC", "SMBC", "Zach Weinersmith · SMBC",
           "https://www.smbc-comics.com/comic/rss", "https://www.smbc-comics.com/",
           ("www.smbc-comics.com", "smbc-comics.com")),
)
MAX_FEED=512_000
MAX_IMAGE=6*1024*1024
MAX_PIXELS=12_000_000
MAX_TOTAL=24*1024*1024
HISTORY=16
FORMATS={"PNG":"image/png","JPEG":"image/jpeg","WEBP":"image/webp","GIF":"image/gif"}

def safe_url(url, hosts):
    if not isinstance(url,str) or len(url)>1800 or any(ord(c)<33 for c in url):
        return False
    try:
        p=urlparse(url)
        return p.scheme=="https" and p.hostname in hosts and p.port in (None,443) and not p.username and not p.password
    except ValueError:
        return False

def page_hosts(src):
    host=urlparse(src.page).hostname
    return (host,host.removeprefix("www."),"www."+host.removeprefix("www."))

class RestrictedRedirect(HTTPRedirectHandler):
    def __init__(self,hosts):
        self.hosts=hosts
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not safe_url(newurl,self.hosts):
            raise ValueError("Unexpected publisher redirect")
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def download(url,hosts,limit):
    if not safe_url(url,hosts):raise ValueError("Unexpected publisher URL")
    request=Request(url,headers={"User-Agent":"MeteoSK/1.0 (personal RSS reader)","Accept":"*/*"})
    with build_opener(RestrictedRedirect(hosts)).open(request,timeout=10) as res:
        if not safe_url(res.geturl(),hosts):raise ValueError("Unexpected final URL")
        raw=res.read(limit+1)
    if len(raw)>limit:raise ValueError("Publisher response too large")
    return raw

class Images(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True);self.items=[]
    def handle_starttag(self,tag,attrs):
        if tag=="img":
            a=dict(attrs)
            self.items.append((a.get("src",""),a.get("title") or a.get("alt") or ""))

@dataclass(frozen=True)
class Comic:
    id:str
    title:str
    url:str
    image:str
    at:float
    alt:str=""

def parse(index,raw):
    src=SOURCES[index]
    if len(raw)>MAX_FEED or b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
        raise ValueError("Invalid feed")
    root=ET.fromstring(raw)
    if root.tag!="rss":raise ValueError("Not an RSS feed")
    result={}
    for item in root.findall("./channel/item")[:40]:
        title=" ".join((item.findtext("title") or "").split())[:160]
        link=(item.findtext("link") or "").strip()
        if not title or not safe_url(link,page_hosts(src)) or (src.prefix and not title.startswith(src.prefix)):
            continue
        if index==2 and (item.findtext("category") or "")!="Comics":continue
        try: at=parsedate_to_datetime(item.findtext("pubDate")).timestamp()
        except (ValueError,TypeError,OverflowError,AttributeError):continue
        if not 0<at<=time.time()+86400:continue
        parser=Images();parser.feed(item.findtext("description") or "")
        candidates=[(el.get("url",""),"") for el in item.findall("enclosure") if el.get("type","").startswith("image/")]
        candidates+=parser.items
        image,alt=next(((u,a) for u,a in candidates if safe_url(u,src.images)),("",""))
        ident=hashlib.sha256((str(index)+":"+link).encode()).hexdigest()[:20]
        result[ident]=Comic(ident,title,link,image,at," ".join(alt.split())[:600])
    if not result:raise ValueError("No comic entries")
    return sorted(result.values(),key=lambda x:x.at,reverse=True)[:HISTORY]

def image_data(raw):
    if not raw or len(raw)>MAX_IMAGE:raise ValueError("Invalid image size")
    with Image.open(io.BytesIO(raw)) as im:
        if im.format not in FORMATS or im.width*im.height>MAX_PIXELS:raise ValueError("Unsupported comic image")
        mime=FORMATS[im.format];im.verify()
    with Image.open(io.BytesIO(raw)) as im:
        im.load()
        # A separate bounded native rendering, original bytes for the phone.
        im=ImageOps.exif_transpose(im).convert("RGBA")
        im.thumbnail((1800,1800),Image.Resampling.LANCZOS)
        preview=Image.new("RGB",im.size,"white");preview.paste(im,mask=im.getchannel("A"))
    return raw,mime,preview

class PublicationCursor:
    """Track each publisher independently, including across service restarts.

    The first successful feed is a silent baseline. Older backfill, edited
    articles and reordered/replayed feeds must not generate new notices.
    """
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else None
        self.sources = {}
        if self.path is not None:
            try:
                with self.path.open("rb") as f:
                    data = json.loads(f.read(65537))
                for src in SOURCES:
                    row = data.get(src.feed, {})
                    stamp, ids = row.get("at"), row.get("ids")
                    if (type(stamp) in (int, float) and math.isfinite(stamp)
                            and 0 < stamp <= time.time()+86400
                            and isinstance(ids, list) and 0 < len(ids) <= 128
                            and all(isinstance(x, str) and re.fullmatch(r"[a-f0-9]{20}", x) for x in ids)):
                        self.sources[src.feed] = {"at": stamp, "ids": ids}
            except (OSError, ValueError, TypeError, AttributeError, OverflowError):
                pass

    def observe(self, index, entries, now):
        if not entries:
            return []
        key = SOURCES[index].feed
        old = self.sources.get(key)
        known = set(old["ids"]) if old else set()
        # Notify recent actual publications only, not a feed's initial history.
        # Equal-second issues are distinct, and old known IDs cannot re-alert
        # even if a publisher edits its date.
        new = [e for e in entries if old and e.id not in known
               and e.at >= old["at"] and now-86400 <= e.at <= now+86400]
        ids = list(dict.fromkeys([e.id for e in sorted(entries, key=lambda e:e.at, reverse=True)]
                                 + (old["ids"] if old else [])))[:128]
        row = {"at": max([e.at for e in entries] + ([old["at"]] if old else [])), "ids": ids}
        if row != old:
            self.sources[key] = row
            self.save()
        return new

    def save(self):
        if self.path is None:
            return
        tmp = None
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".comic-notices-", dir=self.path.parent)
            with os.fdopen(fd, "w") as f:
                json.dump(self.sources, f, separators=(",", ":"))
            os.replace(tmp, self.path)
        except OSError:
            # Keep the in-session cursor even when storage is unavailable.
            pass
        finally:
            if tmp and os.path.exists(tmp):
                try: os.unlink(tmp)
                except OSError: pass


class Reader:
    def __init__(self):
        self.lock=threading.RLock();self.wake=threading.Event()
        self.lists=[[] for _ in SOURCES];self.checked=[0.]*len(SOURCES)
        self.errors=[False]*len(SOURCES);self.images=OrderedDict();self.failed={}
        self.queue=OrderedDict();self.inflight=None;self.refresh=False;self.last_refresh=-3600.
    def update(self,index,entries,at=None):
        with self.lock:
            old={x.id:x for x in self.lists[index]};old.update({x.id:x for x in entries})
            self.lists[index]=sorted(old.values(),key=lambda x:x.at,reverse=True)[:HISTORY]
            retained={x.id for group in self.lists for x in group}
            self.failed={k:v for k,v in self.failed.items() if k in retained}
            self.checked[index]=time.time() if at is None else at;self.errors[index]=False
            if self.lists[index]:self.request(self.lists[index][0].id)
    def find(self,ident):
        for i,group in enumerate(self.lists):
            for entry in group:
                if entry.id==ident:return i,entry
        return None
    def request(self,ident):
        with self.lock:
            item=self.find(ident)
            if not item or not item[1].image:return False
            if ident in self.images:self.images.move_to_end(ident);return True
            if ident==self.inflight:return True
            if time.monotonic()-self.failed.get(ident,-3600)<900:return True
            if len(self.queue)>=24 and ident not in self.queue:self.queue.popitem(last=False)
            self.queue[ident]=item;self.wake.set();return True
    def fetch_next(self):
        with self.lock:
            if not self.queue:return False
            ident,(i,entry)=self.queue.popitem(last=False)
            if ident in self.images:return True
            self.inflight=ident
        try:
            pic=image_data(download(entry.image,SOURCES[i].images,MAX_IMAGE))
        except Exception:
            with self.lock:self.failed[ident]=time.monotonic()
        else:
            with self.lock:
                self.images[ident]=pic;self.images.move_to_end(ident);self.failed.pop(ident,None)
                while len(self.images)>8 or sum(len(x[0])+x[2].width*x[2].height*3 for x in self.images.values())>MAX_TOTAL:
                    self.images.popitem(last=False)
        finally:
            with self.lock:self.inflight=None
        return True
    def get(self,ident):
        with self.lock:
            if not self.find(ident):return None
            self.request(ident)
            return self.images.get(ident)
    def refresh_request(self):
        with self.lock:
            if time.monotonic()-self.last_refresh>=300:
                self.refresh=True;self.wake.set()
    def snapshot(self):
        with self.lock:
            return [dict(name=src.name,short=src.short,author=src.author,url=src.page,
                         checked=self.checked[i],error=self.errors[i],
                         entries=[dict(id=x.id,title=x.title,url=x.url,at=x.at,alt=x.alt,
                                       image=bool(x.image),ready=x.id in self.images,
                                       failed=(x.id in self.failed and time.monotonic()-self.failed[x.id]<900))
                                  for x in self.lists[i]])
                    for i,src in enumerate(SOURCES)]

def run(state, cursor_path=None):
    from .notifications import publish_comics
    cursor=PublicationCursor(cursor_path)
    reader=state.comics;due=0.
    while not state.stop_event.is_set():
        reader.wake.clear()
        if time.monotonic()>=due or reader.refresh:
            with reader.lock:
                reader.refresh=False;reader.last_refresh=time.monotonic()
            for i,src in enumerate(SOURCES):
                if state.stop_event.is_set():return
                try:
                    entries=parse(i,download(src.feed,page_hosts(src),MAX_FEED))
                    reader.update(i,entries)
                    now=time.time()
                    publish_comics(state,i,cursor.observe(i,entries,now),now)
                except Exception:
                    with reader.lock:reader.errors[i]=True
                state.bump()
            due=time.monotonic()+(1800 if any(reader.errors) else 10800)
        if reader.fetch_next():state.bump();continue
        reader.wake.wait(min(30,max(1,due-time.monotonic())))
