"""On-demand metadata. Poster hosts are fixed and trailer links only target YouTube."""

from __future__ import annotations

from difflib import SequenceMatcher
from functools import lru_cache
import datetime
import io
import json
import re
import time
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from PIL import Image, ImageOps

TMDB = "https://api.themoviedb.org/3"
CINEMA = "https://v3-cinemeta.strem.io"


def get_json(url, **params):
    if params:
        url += "?" + urlencode(params)
    with urlopen(Request(url, headers={"Accept": "application/json"}), timeout=8) as response:
        return json.loads(response.read(3_000_000))


def best(rows, item, series):
    def normalized(name):
        return re.sub(r"[\W_]", "", name.casefold())

    def quality(row):
        titles = [row.get(k) for k in ("title", "name", "original_title", "original_name")]
        return max(
            (SequenceMatcher(None, normalized(item.title), normalized(t)).ratio() for t in titles if t),
            default=0,
        )

    if not series and item.detail.isdigit():
        rows = [r for r in rows if (r.get("release_date") or r.get("releaseInfo") or "")[:4] == item.detail]
    winner = max(rows, key=quality, default={})
    if quality(winner) < 0.7:
        raise LookupError("No matching title")
    return winner


def from_tmdb(item, series, key):
    kind = "tv" if series else "movie"
    params = dict(api_key=key, language="sk-SK")
    if item.tmdb_id:
        # Weekly items are already identified exactly. Never fuzzy-match them.
        mid=item.tmdb_id
    else:
        search = {"query": item.title}
        if not series and item.detail.isdigit():
            search["primary_release_year"] = item.detail
        matches = get_json(f"{TMDB}/search/{kind}", **params, **search)
        mid = int(best(matches["results"], item, series)["id"])
    obj = get_json(
        f"{TMDB}/{kind}/{mid}",
        **params,
        append_to_response="videos,watch/providers,translations,external_ids",
        include_video_language="sk,cs,en",
    )
    if item.tmdb_id and obj.get("id")!=mid:raise ValueError("Unexpected TMDB title ID")
    descriptions = {
        v["iso_639_1"]: v["data"].get("overview") for v in obj.get("translations", {}).get("translations", [])
    }
    desc = obj.get("overview") or descriptions.get("cs") or descriptions.get("en")
    region = obj.get("watch/providers", {}).get("results", {}).get("SK", {})
    providers = [p["provider_name"] for p in region.get("flatrate", [])]
    trailer = next(
        (t["key"] for t in obj.get("videos",{}).get("results",[]) if t["site"] == "YouTube" and t["type"] == "Trailer"), ""
    )
    poster = obj.get("poster_path") or ""
    runtime = obj.get("runtime") or next(iter(obj.get("episode_run_time", [])), 0)
    imdb_id=(obj.get("external_ids") or {}).get("imdb_id") or obj.get("imdb_id")
    imdb_url=f"https://www.imdb.com/title/{imdb_id}/" if isinstance(imdb_id,str) and re.fullmatch(r"tt[0-9]{7,12}",imdb_id) else ""
    if item.tmdb_id and not imdb_url:
        from .weekly import imdb_search
        imdb_url=imdb_search(item)
    imdb_rating = ""
    if not item.tmdb_id and re.fullmatch(r"tt[0-9]{7,12}",imdb_id or ""):
        try:
            meta = get_json(f"{CINEMA}/meta/{'series' if series else 'movie'}/{imdb_id}.json")["meta"]
            if meta.get("id")==imdb_id:
                imdb_rating = valid_rating(meta.get("imdbRating"))
        except Exception:
            pass
    return dict(
        imdb_url=imdb_url,
        imdb_rating=imdb_rating,
        title=obj.get("title") or obj["name"],
        year=(obj.get("release_date") or obj.get("first_air_date") or "")[:4],
        genres=[g["name"] for g in obj.get("genres",[])],
        desc=desc,
        source="TMDB",
        providers=providers,
        runtime=f"{runtime} min" if runtime else "",
        rating=f"{obj['vote_average']:.1f}" if obj.get("vote_count") else "",
        trailer=trailer,
        poster="https://image.tmdb.org/t/p/w185" + poster if poster.startswith("/") else "",
    )


def valid_rating(value):
    try:
        rating=float(value)
        return f"{rating:.1f}" if 0<=rating<=10 else ""
    except (TypeError,ValueError):
        return ""


def from_cinemeta(item, series):
    kind = "series" if series else "movie"
    rows = get_json(f"{CINEMA}/catalog/{kind}/top/search={quote(item.title, safe='')}.json")["metas"]
    code = best(rows, item, series)["id"]
    if not re.fullmatch(r"tt\d+", code):
        raise ValueError
    obj = get_json(f"{CINEMA}/meta/{kind}/{code}.json")["meta"]
    trailer = next((t.get("source") for t in obj.get("trailers", []) if t.get("type") == "Trailer"), "")
    return dict(
        title=obj["name"],
        year=str(obj.get("year") or "")[:4],
        desc=obj.get("description"),
        runtime=obj.get("runtime") or "",
        genres=obj.get("genres") or [],
        source="Cinemeta",
        imdb_url=f"https://www.imdb.com/title/{code}/",
        rating=valid_rating(obj.get("imdbRating")),
        imdb_rating=valid_rating(obj.get("imdbRating")),
        providers=[],
        trailer=trailer,
        poster=f"https://images.metahub.space/poster/small/{code}/img",
    )


def prepare(data):
    data["cover"] = data["qr"] = None
    if data["poster"]:
        try:
            with urlopen(data["poster"], timeout=7) as r:
                photo = Image.open(io.BytesIO(r.read(2_000_000)))
                if photo.width * photo.height < 4_000_000:
                    data["cover"] = ImageOps.fit(
                        photo.convert("RGB"), (130, 195), method=Image.Resampling.LANCZOS
                    )
        except (OSError, ValueError, Image.DecompressionBombError):
            pass
    if re.fullmatch("[a-zA-Z0-9_-]{11}", data["trailer"] or ""):
        import qrcode

        data["qr"] = qrcode.make("https://youtu.be/" + data["trailer"], box_size=6, border=4).convert("RGB")
    return data


@lru_cache(maxsize=12)
def lookup(item, series, key, hour):
    if key:
        try:
            return prepare(from_tmdb(item, series, key))
        except Exception:
            if not item.tmdb_id:
                pass
    if item.tmdb_id:
        from .weekly import imdb_search
        return prepare(dict(title=item.title,year=item.detail,genres=[],desc="Detail TMDB dočasne nedostupný.",
                            source="TMDB",providers=[],runtime="",rating=item.rating,trailer="",poster="",
                            imdb_url=imdb_search(item)))
    return prepare(from_cinemeta(item, series))


def run_details(cfg, state):
    while not state.stop_event.is_set():
        state.detail_wake.wait()
        state.detail_wake.clear()
        with state.lock:
            request = state.detail_request
        if not request or state.stop_event.is_set():
            continue
        try:
            data = lookup(*request, cfg.tmdb_key, int(time.time() / 3600))
        except Exception:
            data = {"error": "Detail sa nepodarilo načítať"}
        with state.lock:
            if request == state.detail_request:
                state.detail_data = data
                state.generation += 1


def remember_chart(path, state):
    path = path.with_name(".media-history.json")
    day = time.strftime("%Y-%m-%d")
    yesterday = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
    try:
        log = json.loads(path.read_text())
        previous = log.get(yesterday)
        if not (
            isinstance(previous, list)
            and len(previous) == 2
            and all(isinstance(group, list) for group in previous)
        ):
            previous = None
    except (OSError, ValueError, AttributeError):
        previous = None
    with state.lock:
        current = [[x.title.casefold() for x in group] for group in state.media]
        state.previous_chart = previous
        state.generation += 1
    try:
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({day: current, yesterday: previous}))
        tmp.replace(path)
    except OSError:
        pass
