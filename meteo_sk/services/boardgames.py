"""Private, token-authorized BGG XML API client and local list import.

BGG does not document a Bestsellers endpoint in XML API2. That list is
explicitly a user-imported snapshot of the official Bestsellers page.
Never scrape undocumented web endpoints or present an import as live.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict
from io import BytesIO
import html
import re
import time
from urllib.parse import urlparse, urlencode
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.error import HTTPError
import xml.etree.ElementTree as ET
from PIL import Image, ImageOps

HOT_URL = "https://boardgamegeek.com/hotness"
BEST_URL = "https://boardgamegeek.com/trends/bestsellers"
API_DOC = "https://boardgamegeek.com/using_the_xml_api"
API = "https://boardgamegeek.com/xmlapi2/"
MAX_GAMES = 50
CDN = {"cf.geekdo-images.com", "geekdo-images.com"}


@dataclass(frozen=True)
class Game:
    id: int
    title: str
    year: int | None = None
    thumb: str = ""
    rating: float | None = None
    weight: float | None = None
    players: str = ""
    duration: str = ""
    age: int | None = None
    rank: int | None = None
    description: str = ""
    categories: tuple = ()
    mechanisms: tuple = ()
    detailed: bool = False


def safe_id(value):
    return int(value) if re.fullmatch(r"[1-9][0-9]{0,8}", str(value)) else None


def imports(text):
    """One ID, BGG game URL, or ID/URL | title per line. Order = rank."""
    if not isinstance(text, str) or len(text) > 16000:
        raise ValueError("Príliš dlhý zoznam")
    games = []
    for line in text.splitlines():
        if not line.strip():
            continue
        item, sep, title = line.partition("|")
        item = item.strip()
        ident = safe_id(item)
        if ident is None:
            url = urlparse(item)
            match = re.fullmatch(r"/(?:boardgame|boardgameexpansion|thing)/([1-9][0-9]{0,8})(?:/([^/?#]+))?/?", url.path)
            if url.scheme != "https" or url.netloc not in ("boardgamegeek.com", "www.boardgamegeek.com") or not match:
                raise ValueError("Použi BGG odkaz alebo číselné ID hry")
            ident = int(match.group(1))
            if not title.strip() and match.group(2):
                title = match.group(2).replace("-", " ").title()
        if any(g.id == ident for g in games) or len(games) >= MAX_GAMES:
            raise ValueError("Najviac 50 rôznych hier")
        title = title.strip()
        if len(title)>160 or (title and not title.isprintable()):
            raise ValueError("Neplatný názov hry")
        games.append(Game(ident,title or f"Hra #{ident}"))
    return games


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def fetch(url, token="", limit=1_000_000):
    headers = {"User-Agent":"MeteoSK/1.0 (personal board-game dashboard)", "Accept":"application/xml" if token else "image/*"}
    if token:
        headers["Authorization"] = "Bearer " + token
    with build_opener(NoRedirect()).open(Request(url,headers=headers),timeout=12 if token else 5) as res:
        data = res.read(limit+1)
        if len(data)>limit:
            raise ValueError("Odpoveď príliš veľká")
        return data


def xml(token, endpoint, params):
    if not token:
        raise ValueError("BGG token nie je nastavený")
    data=fetch(API+endpoint+"?"+urlencode(params),token,4_000_000)
    if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
        raise ValueError("Neplatné XML")
    root=ET.fromstring(data)
    if root.tag!="items":
        raise ValueError("Neplatná odpoveď BGG")
    return root


def val(item,path,default=""):
    node=item.find(path)
    return node.get("value",default) if node is not None else default


def integer(value):
    try:
        n=int(value)
        return n if n>0 else None
    except (TypeError,ValueError):
        return None


def number(value,maximum):
    try:
        n=float(value)
        return round(n,2) if 0<n<=maximum else None
    except (TypeError,ValueError):
        return None


def thumb_url(value):
    u=urlparse((value or "").strip())
    return u.geturl() if u.scheme=="https" and u.netloc in CDN else ""


def parse_hot(root):
    rows=[]
    for item in root.findall("item"):
        ident=safe_id(item.get("id"));rank=integer(item.get("rank"));title=val(item,"name").strip()
        if ident and rank and title:
            rows.append((rank,Game(ident,title[:160],integer(val(item,"yearpublished")),thumb_url(val(item,"thumbnail")))))
    rows.sort(key=lambda t:t[0])
    if not rows or len({g.id for _,g in rows})!=len(rows) or [r for r,_ in rows]!=list(range(1,len(rows)+1)):
        raise ValueError("BGG nevrátil úplný rebríček")
    return [g for _,g in rows[:MAX_GAMES]]



def span(lo,hi,suffix=""):
    a,b=integer(lo),integer(hi)
    return (f"{a}–{b}" if a and b and a!=b else str(a or b))+suffix if a or b else ""


def parse_details(root):
    out={}
    for item in root.findall("item"):
        ident=safe_id(item.get("id"))
        title=val(item,'name[@type="primary"]').strip()
        if not ident or not title:
            continue
        rating=number(val(item,"statistics/ratings/average"),10)
        weight=number(val(item,"statistics/ratings/averageweight"),5)
        rank=integer(val(item,'statistics/ratings/ranks/rank[@name="boardgame"]'))
        desc=html.unescape(item.findtext("description",""))
        desc=re.sub(r"<[^>]*>"," ",desc)
        desc=" ".join(desc.split())[:1800]
        links=lambda kind:tuple(dict.fromkeys(x.get("value","")[:70] for x in item.findall(f'link[@type="{kind}"]') if x.get("value")))[:8]
        out[ident]=Game(ident,title[:160],integer(val(item,"yearpublished")),thumb_url(item.findtext("thumbnail") or item.findtext("image")),rating,weight,
                        span(val(item,"minplayers"),val(item,"maxplayers")),
                        span(val(item,"minplaytime"),val(item,"maxplaytime")," min") or span(val(item,"playingtime"),val(item,"playingtime")," min"),
                        integer(val(item,"minage")),rank,desc,links("boardgamecategory"),links("boardgamemechanic"),True)
    return out


def hot(token):
    return parse_hot(xml(token,"hot",{"type":"boardgame"}))


def details(token, ids):
    ids=list(dict.fromkeys(ids))
    if not 0<len(ids)<=20 or not all(safe_id(i) for i in ids):
        raise ValueError("Neplatná skupina hier")
    return parse_details(xml(token,"thing",{"id":",".join(map(str,ids)),"stats":1}))


def cover(url):
    if not thumb_url(url):
        return None
    raw=fetch(url,limit=800_000)
    with Image.open(BytesIO(raw)) as im:
        if im.width*im.height>4_000_000:
            return None
        return ImageOps.contain(im.convert("RGB"),(240,240),Image.Resampling.LANCZOS)


def public_game(g, covers):
    data=asdict(g)
    data.pop("thumb",None)
    data["cover"]=g.id in covers
    return data


def request(s, ident):
    if ident not in set(s.bgg_lists[0]+s.bgg_lists[1]):
        return False
    game=s.bgg_games.get(ident)
    if s.bgg_configured and game and (not game.detailed or (game.thumb and ident not in s.bgg_covers)):
        s.bgg_pending.add(ident)
        s.bgg_wake.set()
    return True


def run(cfg,s):
    token=cfg.token.strip() if isinstance(cfg.token,str) else ""
    imported=imports(cfg.bestsellers)
    with s.lock:
        s.bgg_configured=bool(token)
        s.bgg_lists[1]=[g.id for g in imported]
        s.bgg_games.update({g.id:g for g in imported})
        s.bgg_imported_at=cfg.imported_at
        s.bgg_status="Načítavam BGG…" if token else "Nastav BGG token"
        s.generation+=1
    if not token:
        return
    due=0.;last_fetch=0.;retry={};cover_retry={}
    def throttled(call,*args):
        nonlocal last_fetch
        if s.stop_event.wait(max(0,5-(time.monotonic()-last_fetch))):
            return None
        last_fetch=time.monotonic()
        return call(token,*args)
    def enrich(ids):
        if not ids: return
        with s.lock:
            missing=[i for i in ids if i in s.bgg_games and not s.bgg_games[i].detailed]
        if not missing:return
        result=throttled(details,missing) or {}
        with s.lock:
            for i,g in result.items():
                if i in s.bgg_games:
                    s.bgg_games[i]=g
            if result:s.bgg_status="OK"
            s.generation+=1
        for i in missing:
            if i not in result:retry[i]=time.monotonic()+300
            else:retry.pop(i,None)
    def load_cover(i):
        with s.lock:
            g=s.bgg_games.get(i)
            if not g or not g.thumb or i in s.bgg_covers:return
        if time.monotonic()<cover_retry.get(i,0):return
        try:im=cover(g.thumb)
        except (OSError,ValueError,Image.DecompressionBombError):im=None
        if im is not None:
            with s.lock:
                if i in s.bgg_games:
                    s.bgg_covers[i]=im;s.generation+=1
        else:cover_retry[i]=time.monotonic()+300
    while not s.stop_event.is_set():
        try:
            if time.monotonic()>=due:
                due=time.monotonic()+900
                rows=throttled(hot) or []
                if not rows:return
                with s.lock:
                    s.bgg_lists[0]=[g.id for g in rows]
                    valid=set(s.bgg_lists[0]+s.bgg_lists[1])
                    s.bgg_games={i:g for i,g in s.bgg_games.items() if i in valid}
                    for g in rows:
                        if not s.bgg_games.get(g.id, g).detailed:
                            s.bgg_games[g.id]=g
                    s.bgg_pending.intersection_update(valid)
                    if s.bgg_selected not in s.bgg_lists[s.bgg_tab]:s.bgg_selected=None
                    retry={i:t for i,t in retry.items() if i in valid};cover_retry={i:t for i,t in cover_retry.items() if i in valid}
                    s.bgg_covers={i:im for i,im in s.bgg_covers.items() if i in valid}
                    s.bgg_at=time.time()
                    s.bgg_status="OK"
                    s.generation+=1
                # Prioritize actual names and detail of imports; remaining details load on demand.
                queue=list(dict.fromkeys(s.bgg_lists[0][:4]+s.bgg_lists[1]))
                for i in range(0,len(queue),20):
                    enrich(queue[i:i+20])
                due=time.monotonic()+3600
            with s.lock:
                ids=[i for i in s.bgg_pending if time.monotonic()>=retry.get(i,0)][:1]
                for i in ids:s.bgg_pending.discard(i)
            enrich(ids)
            # At most one cover request per iteration; visible rows and selected
            # games take precedence, never stall all detail requests on thumbnails.
            with s.lock:
                start=s.bgg_page*4
                candidates=list(dict.fromkeys(ids+s.bgg_lists[s.bgg_tab][start:start+4]+s.bgg_lists[0][:4]+s.bgg_lists[1][:4]))
                pending_cover=next((i for i in candidates if i not in s.bgg_covers and
                    i in s.bgg_games and s.bgg_games[i].thumb and time.monotonic()>=cover_retry.get(i,0)),None)
            if pending_cover:load_cover(pending_cover)
        except (OSError,ValueError,ET.ParseError,HTTPError) as err:
            with s.lock:
                s.bgg_status="BGG token odmietnutý" if isinstance(err,HTTPError) and err.code in (401,403) else "BGG nedostupné · skúsim neskôr"
                s.generation+=1
            if s.stop_event.wait(60):return
        s.bgg_wake.wait(1);s.bgg_wake.clear()
