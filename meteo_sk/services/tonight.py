"""Film picks for Slovakia and only explicitly followed TVmaze series."""

import datetime as dt
from urllib.error import HTTPError

from .cinema import TMDB, get_json
from .commute import LOCAL
from .local_info import Card, ERRORS

TV = "https://api.tvmaze.com"
GENRES = {
    0: "Všetky žánre",
    28: "Akčný",
    12: "Dobrodružný",
    16: "Animovaný",
    35: "Komédia",
    80: "Krimi",
    99: "Dokument",
    18: "Dráma",
    10751: "Rodinný",
    14: "Fantasy",
    27: "Horor",
    9648: "Mysteriózny",
    10749: "Romantický",
    878: "Sci-fi",
    53: "Triler",
    10752: "Vojnový",
    37: "Western",
}


def search(query):
    rows = get_json(TV + "/search/shows", q=query)
    results = []
    for row in rows[:8]:
        show = row["show"]
        year = (show.get("premiered") or "")[:4]
        label = " · ".join(filter(None, [show["name"], year, show.get("language")]))
        results.append({"id": int(show["id"]), "name": " ".join(label.split())[:100]})
    return results


def episode(item, now):
    ident = item["id"]
    link = f"https://www.tvmaze.com/shows/{ident}"
    show = get_json(f"{TV}/shows/{ident}", embed="nextepisode")
    if show["id"] != ident:
        raise ValueError
    ep = show.get("_embedded", {}).get("nextepisode")
    if not ep:
        status = "Seriál sa skončil" if show.get("status") == "Ended" else "Ďalší termín neoznámili"
        return "", Card(show["name"], status, "", link)
    stamp = ep.get("airstamp")
    if stamp:
        start = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00")).astimezone(LOCAL)
        day = start.date()
        when = start.strftime("%d.%m. %H:%M")
        expired = start <= now
    else:
        day = dt.date.fromisoformat(ep["airdate"])
        when = day.strftime("%d.%m.%Y")
        expired = day < now.date()
    if expired:
        return "", Card(show["name"], "Čakám na ďalší termín", "", link)
    code = "Špeciál" if not ep.get("number") else f"S{ep['season']:02d}E{ep['number']:02d}"
    title = ep.get("name") or ""
    return day.isoformat() + when, Card(show["name"], (code + "  " + title).strip(), when, link)


def picks(cfg, stop):
    params = dict(
        api_key=cfg.tmdb_key,
        language="sk-SK",
        watch_region="SK",
        with_watch_monetization_types="flatrate",
        sort_by="popularity.desc",
        include_adult="false",
        **{"vote_average.gte": cfg.min_rating, "vote_count.gte": 100},
    )
    if cfg.genre:
        params["with_genres"] = cfg.genre
    data = get_json(TMDB + "/discover/movie", **params)["results"]
    # Rotate the starting point daily while retaining TMDB's popularity order.
    offset = dt.datetime.now(LOCAL).date().toordinal() % max(1, len(data))
    result = []
    for film in (data[offset:] + data[:offset])[:12]:
        if stop.is_set() or len(result) >= 8:
            break
        ident = int(film["id"])
        try:
            providers = get_json(f"{TMDB}/movie/{ident}/watch/providers", api_key=cfg.tmdb_key)
        except ERRORS:
            if result:
                break
            raise
        sk = providers["results"].get("SK", {})
        services = ", ".join(p["provider_name"] for p in sk.get("flatrate", []))
        if not services:
            continue
        genre = next((GENRES[g] for g in film["genre_ids"] if g in GENRES), "Film")
        text = f"{genre}  •  {services}"
        if film.get("overview"):
            text += "  •  " + film["overview"]
        result.append(
            Card(
                film["title"],
                text,
                f"{film['vote_average']:.1f} / 10".replace(".", ","),
                f"https://www.themoviedb.org/movie/{ident}/watch?locale=SK",
            )
        )
    return result


def refresh(cfg, state):
    now = dt.datetime.now(LOCAL)
    episodes = []
    for item in cfg.shows:
        if state.stop_event.is_set():
            return
        try:
            episodes.append(episode(item, now))
        except ERRORS:
            episodes.append(("", Card(item["name"], "TVmaze je nedostupné")))
        if state.stop_event.wait(0.6):
            return
    episodes.sort(key=lambda row: row[0] or "z")
    with state.lock:
        state.tonight[1] = [row for _, row in episodes]
        state.tonight_notes[1] = "" if episodes else "Vyber seriály v mobile v časti Večer"
        state.generation += 1
    movies = []
    if not cfg.tmdb_key or not isinstance(cfg.tmdb_key, str):
        note = "V mobile doplň API kľúč TMDB (v3)"
    else:
        try:
            movies = picks(cfg, state.stop_event)
            note = "" if movies else "Skús iný žáner alebo hodnotenie"
        except HTTPError as exc:
            note = "Skontroluj kľúč TMDB" if exc.code in (401, 403) else "TMDB je nedostupné"
        except ERRORS:
            note = "TMDB je nedostupné"
    with state.lock:
        state.tonight[0] = movies
        state.tonight_notes[0] = note
        state.generation += 1


def run_tonight(cfg, state):
    while not state.stop_event.is_set():
        state.tonight_wake.clear()
        refresh(cfg, state)
        # Throttle manual updates. The episode API refreshes on its own schedule.
        if state.stop_event.wait(60):
            return
        state.tonight_wake.wait(3540)
