"""TMDB official seven-day movie and TV charts (not IMDb rankings)."""
from __future__ import annotations

import math
import time
from urllib.parse import urlencode

from . import cinema
from ..state import MediaTitle

IMDB_CHARTS=("https://www.imdb.com/chart/moviemeter/","https://www.imdb.com/chart/tvmeter/")
INTERVAL=10800
RETRY=900
MAX_AGE=86400
NOTICE="This product uses the TMDB API but is not endorsed or certified by TMDB."


def parse(raw,series):
    if not isinstance(raw,dict) or not isinstance(raw.get("results"),list):
        raise ValueError("Invalid trending chart")
    rows=[];seen=set()
    for entry in raw["results"][:40]:
        if not isinstance(entry,dict):continue
        ident=entry.get("id")
        if type(ident) is not int or not 1<=ident<=2147483647 or ident in seen:continue
        title=entry.get("name" if series else "title")
        orig=entry.get("original_name" if series else "original_title")
        title=title or orig
        if not isinstance(title,str) or not title.strip():continue
        stamp=entry.get("first_air_date" if series else "release_date")
        year=stamp[:4] if isinstance(stamp,str) and len(stamp)>=4 and stamp[:4].isascii() and stamp[:4].isdigit() else ""
        vote=entry.get("vote_average");count=entry.get("vote_count")
        score=f"{vote:.1f}" if type(vote) in (int,float) and math.isfinite(vote) and 0<=vote<=10 and type(count) is int and count>0 else ""
        rows.append(MediaTitle(" ".join(title.split())[:180],year,ident,score,
                               " ".join(orig.split())[:180] if isinstance(orig,str) else ""))
        seen.add(ident)
        if len(rows)>=10:break
    if not rows:raise ValueError("Empty trending chart")
    return rows


def imdb_search(item):
    return "https://www.imdb.com/find/?"+urlencode({"q":item.original_title or item.title,"s":"tt"})


def refresh(cfg,state):
    key=cfg.tmdb_key
    if not isinstance(key,str) or not key.strip():
        with state.lock:
            state.weekly_status=["Pridaj TMDB API kľúč"]*2
            state.weekly_titles=[[],[]];state.weekly_at=[0.,0.]
            state.generation+=1
        return False
    ok=True
    for series,kind in enumerate(("movie","tv")):
        if state.stop_event.is_set():return False
        try:
            rows=parse(cinema.get_json(f"{cinema.TMDB}/trending/{kind}/week",api_key=key,language="sk-SK"),series)
        except Exception:
            ok=False
            with state.lock:
                if time.time()-state.weekly_at[series]>=MAX_AGE:
                    state.weekly_titles[series]=[];state.weekly_at[series]=0.
                state.weekly_status[series]="Staršie dáta · obnova zlyhala" if state.weekly_at[series] else "TMDB nedostupné"
                state.generation+=1
        else:
            with state.lock:
                state.weekly_titles[series]=rows;state.weekly_at[series]=time.time()
                state.weekly_status[series]=""
                if state.media_weekly and state.media_tab==series and len(rows)<=5:state.media_page=0
                state.generation+=1
    return ok


def request(state):
    with state.lock:
        if time.monotonic()-state.weekly_last_request>=300:
            state.weekly_wake.set()


def run(cfg,state):
    with state.lock:state.weekly_configured=bool(isinstance(cfg.tmdb_key,str) and cfg.tmdb_key.strip())
    if not state.weekly_configured:
        refresh(cfg,state)
        return
    while not state.stop_event.is_set():
        state.weekly_wake.clear()
        with state.lock:state.weekly_last_request=time.monotonic()
        ok=refresh(cfg,state)
        state.weekly_wake.wait(INTERVAL if ok else RETRY)
