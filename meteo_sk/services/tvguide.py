"""Current broadcasts from EPGShare01's published SK XMLTV download.

Personal legal EPG use only: https://epgshare01.online/
The source contains regional SK editions, including common Czech channels.
No live streams, accounts, credentials or programme descriptions are used.
"""
from __future__ import annotations

from dataclasses import dataclass
import datetime as dt
import gzip
import io
import re
import time
import unicodedata
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET

from . import cinema

SOURCE = "https://epgshare01.online/epgshare01/epg_ripper_SK1.xml.gz"
GUIDE_URL = "https://livetv.skylink.sk/"
SOURCE_INFO = "https://epgshare01.online/"
# A practical selection, not the user's confirmed subscription or a full lineup.
# Explicitly mapped SK edition IDs, not fuzzy names or CZ variants.
GROUPS = (
    ("Slovenské", (
        ("Jednotka.HD.sk", "Jednotka"), ("Dvojka.HD.sk", "Dvojka"),
        ("Markíza.HD.sk", "Markíza"), ("JOJ.HD.sk", "JOJ"),
        ("Doma.HD.sk", "Doma"), ("DAJTO.HD.sk", "Dajto"),
        ("Plus.HD.sk", "JOJ Plus"), ("Wau.HD.sk", "JOJ WAU"),
        ("Markíza.KRIMI.HD.sk", "Markíza Krimi"), ("Markíza.Klasik.HD.sk", "Markíza Klasik"),
        ("JOJ.24.HD.sk", "JOJ 24"), (":24.HD.sk", "STVR 24"),
    )),
    ("České", (
        ("ČT1.HD.sk", "ČT1"), ("ČT2.HD.sk", "ČT2"),
        ("ČT24.HD.sk", "ČT24"), ("ČT.:D.-.ČT.Art.HD.sk", "ČT :D / art"),
        ("Nova.Intl..HD.sk", "Nova International"), ("Prima.SK.HD.sk", "Prima SK"),
        ("Prima.COOL.SK.HD.sk", "Prima COOL SK"), ("Prima.Krimi.HD.sk", "Prima KRIMI"),
        ("Prima.LOVE.SK.HD.sk", "Prima LOVE SK"),
    )),
    ("Filmy", (
        ("CANAL+.Action.HD.sk", "CANAL+ Action"), ("JOJ.Cinema.HD.sk", "JOJ Cinema"),
        ("HBO.HD.sk", "HBO"), ("HBO2.HD.sk", "HBO 2"), ("HBO3.HD.sk", "HBO 3"),
        ("Cinemax.HD.sk", "Cinemax"), ("Cinemax.2.HD.sk", "Cinemax 2"),
        ("Filmbox.HD.sk", "FilmBox"), ("Filmbox.Extra.HD.sk", "FilmBox Extra"),
        ("Film.Europe.HD.sk", "Film Europe"), ("AMC.HD.sk", "AMC"),
    )),
    ("Šport", (
        (":ŠPORT.HD.sk", "STVR Šport"), ("JOJ.ŠPORT.HD.sk", "JOJ Šport"),
        ("CANAL+.Sport.HD.sk", "CANAL+ Sport"), ("Nova.Sport.1.HD.sk", "Nova Sport 1"),
        ("Nova.Sport.2.HD.sk", "Nova Sport 2"), ("Nova.Sport.3.HD.sk", "Nova Sport 3"),
        ("Nova.Sport.4.HD.sk", "Nova Sport 4"), ("Nova.Sport.5.HD.sk", "Nova Sport 5"),
        ("Nova.Sport.6.HD.sk", "Nova Sport 6"), ("Eurosport.1.HD.sk", "Eurosport 1"),
        ("Eurosport.2.HD.sk", "Eurosport 2"), ("Sport1.HD.sk", "Sport1"),
        ("Sport2.HD.sk", "Sport2"),
    )),
    ("Ďalšie", (
        ("Discovery.Channel.HD.sk", "Discovery"), ("History.HD.sk", "History"),
        ("Viasat.History.HD.sk", "Viasat History"), ("Viasat.Nature.HD.sk", "Viasat Nature"),
        ("Spektrum.HD.sk", "Spektrum"), ("BBC.Earth.HD.sk", "BBC Earth"),
        ("JOJ.Svet.HD.sk", "JOJ Svet"), ("Animal.Planet.HD.sk", "Animal Planet"),
        ("Cartoon.Network.HD.sk", "Cartoon Network"), ("Disney.Channel.sk", "Disney Channel"),
        ("Nickelodeon.sk", "Nickelodeon"), ("Minimax.sk", "Minimax"),
    )),
)
CHANNELS = {cid: name for _, group in GROUPS for cid,name in group}
FILM_CHANNELS = {cid for cid, _ in GROUPS[2][1]}
MAX_COMPRESSED = 5_000_000
MAX_RAW = 32_000_000
FETCH_INTERVAL = 6 * 3600
RATING_TTL = 24 * 3600
STAMP = re.compile(r"[0-9]{14} [+-][0-9]{4}")
YEAR = re.compile(r"(?:19|20)[0-9]{2}")


@dataclass(frozen=True)
class Programme:
    title: str
    start: float
    stop: float
    year: str = ""
    kind: str = ""
    directors: tuple[str,...] = ()
    actors: tuple[str,...] = ()


def timestamp(raw):
    if not isinstance(raw, str) or not STAMP.fullmatch(raw):
        raise ValueError("Invalid XMLTV timestamp")
    return dt.datetime.strptime(raw, "%Y%m%d%H%M%S %z").timestamp()


def normalize(text):
    return "".join(ch for ch in unicodedata.normalize("NFKC", text).casefold() if ch.isalnum())


def program_kind(cid, categories, series, year):
    if not year:
        return ""
    # No ratings for news, live sports, TV magazines, advertisements or
    # unnamed shows; movie channels and explicit fiction genres only.
    cat = " ".join(normalize(s) for s in categories)
    bad = ("správ", "sprav", "šport", "sport", "futbal", "fotbal", "hokej", "magazín",
           "reality", "publicist", "zábav", "nevysiela", "reklam")
    if any(normalize(s) in cat for s in bad):
        return ""
    genres = ("film","drám","drama","komédi","komedi","akčn","akc","detekt",
              "krimi","thriller","horor","romant","dobrodruž","dobrodruz",
              "sci-fi","fantasy","seriál","serial","western","animov","rozpráv")
    if cid not in FILM_CHANNELS and not any(normalize(s) in cat for s in genres):
        return ""
    return "series" if series else "movie"


class BoundedXML:
    """Streaming decompression with hard byte limit and no XML entities."""
    def __init__(self, stream):
        self.stream=stream
        self.total=0
        self.tail=b""

    def read(self, size=-1):
        # iterparse requests bounded chunks; also bound unqualified reads.
        size=min(65536,size) if size>=0 else 65536
        data=self.stream.read(size)
        self.total+=len(data)
        if self.total>MAX_RAW or b"<!ENTITY" in (self.tail+data).upper():
            raise ValueError("XMLTV size/entity limit")
        self.tail=data[-16:]
        return data


def parse_epg(blob, now):
    if len(blob)>MAX_COMPRESSED:
        raise ValueError("XMLTV compressed limit")
    result = {}
    with gzip.GzipFile(fileobj=io.BytesIO(blob)) as stream:
        parser = ET.iterparse(BoundedXML(stream), events=("start","end"))
        _,root = next(parser)
        if root.tag != "tv":
            raise ValueError("Not XMLTV")
        for event,item in parser:
            if event != "end" or item.tag not in ("channel","programme"):
                continue
            if item.tag=="programme":
                cid=item.get("channel")
                if cid in CHANNELS:
                    try:
                        start,stop=timestamp(item.get("start")),timestamp(item.get("stop"))
                        title=" ".join((item.findtext("title") or "").split())[:200]
                        year=(item.findtext("date") or "").strip()[:4]
                        if not YEAR.fullmatch(year):year=""
                        if title and start < stop <= start+24*3600 and stop>now and start<now+48*3600:
                            cats=[x.text or "" for x in item.findall("category")]
                            series=item.find("episode-num") is not None
                            kind=program_kind(cid,cats,series,year)
                            directors=tuple(" ".join((x.text or "").split())[:100] for x in item.findall("credits/director")[:5]) if kind else ()
                            actors=tuple(" ".join((x.text or "").split())[:100] for x in item.findall("credits/actor")[:8]) if kind else ()
                            result.setdefault(cid,[]).append(Programme(title,start,stop,year,kind,directors,actors))
                    except (ValueError,TypeError):
                        pass
            root.clear()
    # Deterministic dedup; when provider overlaps, current selects latest start.
    return {cid:tuple(sorted(set(progs),key=lambda p:(p.start,p.stop,p.title))) for cid,progs in result.items()}


def current(progs, now):
    return max((p for p in progs if p.start<=now<p.stop),key=lambda p:(p.start,p.stop),default=None)


def key(p):
    return (p.title,p.year,p.kind,p.directors,p.actors)


def fetch():
    req=Request(SOURCE,headers={"User-Agent":"MeteoSK-RPi/TVGuide","Accept":"application/gzip"})
    with urlopen(req, timeout=25) as response:
        return response.read(MAX_COMPRESSED+1)


def refresh(state):
    try:
        now=time.time()
        rows=parse_epg(fetch(), now)
        if not any(current(progs,now) for progs in rows.values()):
            raise ValueError("No current data")
        with state.lock:
            state.tv_programmes=rows
            state.tv_at=time.time()
            state.tv_error=""
            state.generation+=1
        return True
    except Exception:
        with state.lock:
            state.tv_error="Zdroj TV programu nedostupný"
            state.generation+=1
        return False


def exact(rows,p,title_fields,year_field):
    candidates={}
    for row in rows:
        if not isinstance(row,dict):continue
        if not any(isinstance(row.get(f),str) and normalize(row[f])==normalize(p.title) for f in title_fields):continue
        if str(row.get(year_field) or "")[:4]!=p.year:continue
        ident=row.get("id")
        if ident is not None:candidates[ident]=row
    return next(iter(candidates.values())) if len(candidates)==1 else None


def names(values):
    """Match exact person names, accepting only conventional Slovak/Czech -ová."""
    result=set()
    for value in values if isinstance(values,(list,tuple)) else ():
        if not isinstance(value,str):continue
        # The EPG's localized surnames often append "-ová", unlike Cinemeta.
        for term in (value,re.sub(r"ová$","",value,flags=re.I)):
            name=normalize(term)
            if len(name)>5:result.add(name)
    return result


def same_credits(p,meta):
    # A translated title may have a different name in Cinemeta. Require an
    # exact director AND a cast match, never a fuzzy title or year alone.
    return bool(names(p.directors)&names(meta.get("director",[])) and
                names(p.actors)&names(meta.get("cast",[])))


def rating(p,tmdb_key=""):
    """Never use fuzzy matching; rating is optional and source clearly labeled."""
    if p.kind not in ("movie","series") or not p.year:return None
    if tmdb_key:
        try:
            kind="tv" if p.kind=="series" else "movie"
            date_field="first_air_date" if kind=="tv" else "release_date"
            year_field="first_air_date_year" if kind=="tv" else "primary_release_year"
            data=cinema.get_json(f"{cinema.TMDB}/search/{kind}",api_key=tmdb_key,language="cs-CZ",
                                 query=p.title,**{year_field:p.year})
            hit=exact(data.get("results",[]),p,("name","title","original_name","original_title"),date_field)
            if hit and type(hit["id"]) is int and hit.get("vote_count",0)>0:
                value=cinema.valid_rating(hit.get("vote_average"))
                if value:return {"source":"TMDB","value":value,"url":f"https://www.themoviedb.org/{kind}/{hit['id']}"}
        except Exception:pass
    try:
        kind=p.kind
        rows=cinema.get_json(f"{cinema.CINEMA}/catalog/{kind}/top/search={quote(p.title,safe='')}.json").get("metas",[])
        # Cinemeta search provides releaseInfo or year. Normalize but never infer.
        rows=[{**r,"verifiedYear":r.get("releaseInfo") or r.get("year")} for r in rows if isinstance(r,dict)]
        hit=exact(rows,p,("name",),"verifiedYear")
        if hit:
            candidates=[hit]
        elif p.directors and p.actors:
            # Search supports translated titles but returns original/English
            # display names. Validate *all* same-year candidates (max three)
            # against the exact director and cast; an ambiguous result is omitted.
            candidates=[r for r in rows if str(r.get("verifiedYear") or "")[:4]==p.year]
            if len(candidates)>3:return None
        else:return None
        verified={}
        for candidate in candidates:
            code=candidate.get("id","")
            if not isinstance(code,str) or not re.fullmatch(r"tt[0-9]{7,12}",code):continue
            meta=cinema.get_json(f"{cinema.CINEMA}/meta/{kind}/{code}.json").get("meta",{})
            if meta.get("id")!=code or meta.get("type")!=kind or str(meta.get("releaseInfo") or meta.get("year") or "")[:4]!=p.year:continue
            if not hit and not same_credits(p,meta):continue
            value=cinema.valid_rating(meta.get("imdbRating"))
            if value:verified[code]={"source":"IMDb","value":value,"url":f"https://www.imdb.com/title/{code}/"}
        if len(verified)==1:return next(iter(verified.values()))
    except Exception:pass
    return None


def snapshot(state,now=None):
    now=time.time() if now is None else now
    with state.lock:
        groups=[]
        for label,stations in GROUPS:
            rows=[]
            for cid,name in stations:
                p=current(state.tv_programmes.get(cid,()),now)
                cached=state.tv_ratings.get(key(p)) if p else None
                r=cached[1] if cached and now-cached[0]<RATING_TTL else None
                row={"channel":name,"id":cid,"title":p.title if p else None}
                if p:
                    row.update(start=p.start,stop=p.stop,year=p.year,rating=r,
                               csfd="https://www.csfd.cz/hledat/?"+urlencode({"q":p.title+" "+p.year}) if p.kind else "")
                rows.append(row)
            groups.append({"label":label,"rows":rows})
        return {"groups":groups,"at":state.tv_at,"error":state.tv_error,
                "source":SOURCE_INFO,"guide":GUIDE_URL}


def run(state,tmdb_key=""):
    from ..constants import VIEW_TV
    due=0.
    rating_times=[]
    while not state.stop_event.is_set():
        now=time.monotonic()
        if now>=due:
            ok=refresh(state)
            due=now+(FETCH_INTERVAL if ok else 900)
        # One exact lookup per loop, at most eight new attempts per ten minutes,
        # only while someone is viewing this app. Favor the current native group.
        rating_times=[t for t in rating_times if now-t<600]
        if state.viewing(VIEW_TV) and len(rating_times)<8:
            stamp=time.time()
            with state.lock:
                order=list(range(len(GROUPS)))
                if state.tv_group in order:order.remove(state.tv_group);order.insert(0,state.tv_group)
                rows=[current(state.tv_programmes.get(cid,()),stamp) for idx in order for cid,_ in GROUPS[idx][1]]
                p=next((x for x in rows if x and x.kind and (key(x) not in state.tv_ratings or stamp-state.tv_ratings[key(x)][0]>=(RATING_TTL if state.tv_ratings[key(x)][1] else 2*3600))),None)
            if p:
                rating_times.append(now)
                r=rating(p,tmdb_key)
                with state.lock:
                    if len(state.tv_ratings)>=256:
                        oldest=min(state.tv_ratings,key=lambda k:state.tv_ratings[k][0]);state.tv_ratings.pop(oldest)
                    state.tv_ratings[key(p)]=(stamp,r)
                    state.generation+=1
        # A local timestamp tick ensures expired shows disappear without waiting
        # for another network read.
        if state.viewing(VIEW_TV):
            with state.lock:state.generation+=1
        state.stop_event.wait(15)
