"""Director and actor filmographies for the Discover > Director / Actor dropdowns.

Directors come from each catalogue title's director field (Wikidata P57 "director"), actors from
its cast list (Wikidata P161 "cast member"). Both are rebuilt as titles are added to the catalogue.

Sources (all public, no API key):
* Wikidata (CC0, via the wikidata.org Action API): every film, short, TV film and series an item lists the person as
  director (P57) of, plus TV episodes grouped by series. Also the IMDb id (P345) and the
  streaming-catalogue ids Wikidata editors record (Netflix P1874, Prime Video P8055, ...).
* Wikipedia page images: the cover/poster thumbnail of each title's English article,
  relayed and cached on disk by the CDN (/dir/poster/<Qid>.img).

"Where to watch" comes from Wikidata's streaming ids: crowd-sourced, not region-checked and
sometimes out of date (a licensed availability feed such as TMDB watch providers / JustWatch,
keyed by the same IMDb ids, would be more precise). Choosing a service hands the title off to that
Roku channel through cdn/handoff.py.
"""
import difflib
import json
import os
import re
import threading
import time
import urllib.parse

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE_FILE = os.path.join(HERE, "data", "directors_cache.json")
POSTER_DIR = os.path.join(HERE, "data", "dir_posters")
TTL = 7 * 86400
# Wikimedia asks API clients for a descriptive User-Agent (browser-like ones get HTTP 429)
WM_UA = "NEXUS-VOD-demo/1.0 (personal Roku media server; python-urllib)"


def set_contact(email):
    """Wikimedia gives clients that identify a contact higher rate limits (User-Agent policy).
    The address comes from the CDN settings (settings.wikimediaContact in data/db.json)."""
    global WM_UA
    if email:
        WM_UA = f"NEXUS-VOD-demo/1.0 (personal Roku media server; {email}) python-urllib"
IN_HOUSE = {"nexus studio", ""}

# key, Wikidata property, display name, colour, Roku channel id (hand-off: cdn/handoff.py), web URL pattern
SERVICES = [
    ("netflix", "P1874", "Netflix", "0xB1060FFF", "12", "https://www.netflix.com/title/{id}"),
    ("prime", "P8055", "Prime Video", "0x1A98FFFF", "13", "https://www.primevideo.com/detail/{id}"),
    ("disney", "P7595", "Disney+", "0x113CCFFF", "291097", "https://www.disneyplus.com/movies/-/{id}"),
    ("max", "P8298", "Max", "0x002BE7FF", "61322", "https://play.max.com/movie/{id}"),
    ("hulu", "P6466", "Hulu", "0x1CE783FF", "2285", "https://www.hulu.com/movie/{id}"),
    ("appletv", "P9586", "Apple TV", "0x6E6E73FF", "551012", "https://tv.apple.com/movie/{id}"),
    ("paramount", "P13147", "Paramount+", "0x0064FFFF", "31440", "https://www.paramountplus.com/movies/video/{id}"),
    ("peacock", "P11815", "Peacock", "0x5A4FCFFF", "593099", "https://www.peacocktv.com/watch/asset/{id}"),
    ("tubi", "P7760", "Tubi", "0xFA541CFF", "41468", "https://tubitv.com/movies/{id}"),
    ("mubi", "P7299", "MUBI", "0x2C2C2CFF", "", "https://mubi.com/films/{id}"),
    ("kanopy", "P7985", "Kanopy", "0xE04E39FF", "", "https://www.kanopy.com/product/{id}"),
    ("gplay", "P6562", "Google TV", "0x34A853FF", "", "https://play.google.com/store/movies/details?id={id}"),
    ("itunes", "P6398", "iTunes", "0xFA57C1FF", "551012", "https://itunes.apple.com/movie/id{id}"),
]

KINDS = {  # Wikidata class -> label shown on the TV (first match in this order wins)
    "Q5398426": "TV series", "Q1259759": "Miniseries", "Q1261214": "TV special", "Q506240": "TV film",
    "Q17517379": "Short", "Q24862": "Short", "Q93204": "Documentary", "Q202866": "Animation",
    "Q226730": "Film", "Q24869": "Film", "Q11424": "Film",
}

_lock = threading.Lock()
_cache = None
_inflight = {}


def _load():
    global _cache
    if _cache is None:
        try:
            with open(CACHE_FILE) as f:
                _cache = json.load(f)
        except Exception:  # noqa: BLE001
            _cache = {}
    return _cache


def _save():
    tmp = CACHE_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(_cache, f)
    os.replace(tmp, CACHE_FILE)


def _norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


DIRECTOR, ACTOR = "P57", "P161"


def _key(name, prop=DIRECTOR):
    return _norm(name) if prop == DIRECTOR else "cast:" + _norm(name)


def catalog_actors(titles):
    """Distinct cast members of catalogue titles. In-house NEXUS Studio productions are left out
    (their 'cast' are test-card credits), and 'With X' credits become 'X'."""
    seen = {}
    for t in titles:
        if _norm(t.get("director")) in IN_HOUSE:
            continue
        cast = t.get("cast") or []
        if isinstance(cast, str):
            cast = cast.split(",")
        names = []
        for entry in cast:
            names += re.split(r"\s*(?:&|\band\b)\s*", str(entry))
        for name in names:
            name = re.sub(r"^\s*(?:with|and)\s+", "", name, flags=re.I).strip(" .;")
            if len(_norm(name)) < 3:
                continue
            if t not in seen.setdefault(name, []):
                seen[name].append(t)
    out = [{"name": n, "catalogCount": len(ts), "catalogTitles": [t.get("title", "").strip() for t in ts],
            "hints": [(t.get("title", "").strip(), t.get("year")) for t in ts]} for n, ts in seen.items()]
    return sorted(out, key=lambda d: d["name"].split()[-1].lower())


_hints = {}            # actor name -> [(catalogue title, year)] used to pin down the right person


def set_hints(people):
    for p in people:
        if p.get("hints"):
            _hints[p["name"]] = p["hints"]


def catalog_directors(titles):
    """Distinct directors credited on catalogue titles (in-house NEXUS Studio left out)."""
    seen = {}
    for t in titles:
        for name in re.split(r"\s*(?:,|&|/| and )\s*", t.get("director") or ""):
            name = name.strip()
            if _norm(name) in IN_HOUSE:
                continue
            seen.setdefault(name, []).append(t)
    out = [{"name": n, "catalogCount": len(ts), "catalogTitles": [t.get("title", "").strip() for t in ts]} for n, ts in seen.items()]
    return sorted(out, key=lambda d: d["name"].split()[-1].lower())


# --------------------------------------------------------------------------- Wikidata (Action API)
# The SPARQL endpoint gets throttled hard during outages, so this uses the regular wikidata.org API:
# a search for items with "director = <person>" (haswbstatement:P57=Q..) plus entity fetches.
EPISODE = "Q21191270"
_cool = {"api": 0.0, "media": 0.0}   # no requests of that kind before this time (set after an HTTP 429)
_api_lock = threading.Lock()
_last = [0.0]
GAP = 1.0                              # seconds between any two Wikimedia requests


class RateLimited(Exception):
    pass


def _kind(url):
    return "media" if "upload.wikimedia.org" in url or "thumb.wikimedia.org" in url or "Special:FilePath" in url else "api"


def cooldown_left(kind="api"):
    return max(0, int(_cool[kind] - time.time()))


def _wm_get(url, https_get, timeout=25):
    """GET a Wikimedia URL politely: one request at a time, GAP seconds apart, and a back-off
    (Retry-After, at least 5 minutes) after a 429 instead of retrying. Text API calls and image
    downloads back off separately, so a throttled image never blocks synopses or filmographies."""
    import urllib.error
    kind = _kind(url)
    with _api_lock:
        if cooldown_left(kind):
            raise RateLimited()
        wait = GAP - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        try:
            with https_get(url, timeout=timeout, headers={"User-Agent": WM_UA}) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 429:
                try:
                    retry = int(e.headers.get("Retry-After") or 0)
                except ValueError:
                    retry = 0
                _cool[kind] = time.time() + max(retry, 300)
                print(f"  [directors] Wikimedia 429 ({kind}); pausing {max(retry, 300)}s: {url[:90]}", flush=True)
                raise RateLimited() from None
            raise
        finally:
            _last[0] = time.time()


def _api(params, https_get):
    params = dict(params, format="json", formatversion="2")
    url = "https://www.wikidata.org/w/api.php?" + urllib.parse.urlencode(params)
    return json.loads(_wm_get(url, https_get).decode("utf-8"))


def _search_all(query, https_get, cap=2000):
    ids, offset = [], 0
    while offset is not None and len(ids) < cap:
        j = _api({"action": "query", "list": "search", "srsearch": query, "srlimit": 500,
                  "sroffset": offset, "srprop": "", "srinfo": "totalhits"}, https_get)
        ids += [x["title"] for x in j["query"]["search"]]
        offset = (j.get("continue") or {}).get("sroffset")
    return ids


def _entities(ids, https_get):
    out = {}
    ids = list(dict.fromkeys(ids))
    for i in range(0, len(ids), 50):
        j = _api({"action": "wbgetentities", "ids": "|".join(ids[i:i + 50]), "props": "labels|claims|sitelinks/urls",
                  "languages": "en", "sitefilter": "enwiki"}, https_get)
        out.update({k: v for k, v in j.get("entities", {}).items() if "missing" not in v})
    return out


def _vals(ent, prop):
    out = []
    for c in ent.get("claims", {}).get(prop, []):
        v = (c.get("mainsnak") or {}).get("datavalue", {}).get("value")
        if isinstance(v, dict):
            v = v.get("id") or v.get("time")
        if v:
            out.append(v)
    return out


def _year(ent, *props):
    years = [int(t[1:5]) for p in props for t in _vals(ent, p) if isinstance(t, str) and t[1:5].isdigit()]
    return min(years) if years else 0


def _q(uri):
    return uri.rsplit("/", 1)[-1]


def _person(name, https_get, prop=DIRECTOR):
    """The human called `name` with the most credits of this kind (several people can share a name).
    For actors the catalogue title is looked up first and its cast list matched, which also copes with
    misspelt names."""
    if prop == ACTOR:
        q = _person_via_titles(name, https_get)
        if q:
            return q
    found = _api({"action": "wbsearchentities", "search": name, "language": "en", "type": "item", "limit": 10}, https_get)
    cands = [x["id"] for x in found.get("search", []) if _norm(x.get("label")) == _norm(name)]
    humans = [q for q, e in _entities(cands, https_get).items() if "Q5" in _vals(e, "P31")]
    best, most = "", 0
    for q in humans:
        j = _api({"action": "query", "list": "search", "srsearch": f"haswbstatement:{prop}={q}", "srlimit": 1,
                  "srprop": "", "srinfo": "totalhits"}, https_get)
        n = j["query"]["searchinfo"]["totalhits"]
        if n > most:
            best, most = q, n
    return best


def _person_via_titles(name, https_get):
    """Find `name` in the Wikidata cast list (P161) of a catalogue title they appear in."""
    for title, year in _hints.get(name, [])[:2]:
        found = _api({"action": "wbsearchentities", "search": _clean(title).strip(), "language": "en", "type": "item",
                      "limit": 7}, https_get)
        ents = _entities([x["id"] for x in found.get("search", [])], https_get)
        for q, e in ents.items():
            if not any(t in KINDS for t in _vals(e, "P31")):
                continue
            y = _year(e, "P577") or _year(e, "P580")
            try:
                if year and y and abs(int(year) - y) > 1:
                    continue
            except ValueError:
                pass
            cast = _vals(e, ACTOR)
            if not cast:
                continue
            people = _entities(cast, https_get)
            best, score = "", 0.0
            for pq, pe in people.items():
                label = (pe.get("labels", {}).get("en") or {}).get("value", "")
                r = difflib.SequenceMatcher(None, _norm(name), _norm(label)).ratio()
                if r > score:
                    best, score = pq, r
            if score >= 0.82:
                return best
    return ""


def _works(name, https_get, prop=DIRECTOR):
    """Rows shaped like the old SPARQL result: one per film/series, episodes folded into their series."""
    person = _person(name, https_get, prop)
    if not person:
        return []
    ents = _entities(_search_all(f"haswbstatement:{prop}={person}", https_get), https_get)
    rows, series = {}, {}
    for q, e in ents.items():
        types = _vals(e, "P31")
        if EPISODE in types:
            for sq in _vals(e, "P179")[:1]:
                agg = series.setdefault(sq, {"eps": 0, "years": []})
                agg["eps"] += 1
                y = _year(e, "P577")
                if y:
                    agg["years"].append(y)
            continue
        if any(t in KINDS for t in types):
            rows[q] = (e, types)
    missing = [q for q in series if q not in ents]
    ents.update(_entities(missing, https_get))
    out = []
    for q, agg in series.items():
        if q in ents and q not in rows:
            rows[q] = (ents[q], _vals(ents[q], "P31"))
    for q, (e, types) in rows.items():
        r = {"d": person, "w": q, "label": (e.get("labels", {}).get("en") or {}).get("value", ""),
             "year": _year(e, "P577") or _year(e, "P580"), "types": " ".join(types),
             "imdbId": (_vals(e, "P345") or [""])[0], "wiki": (e.get("sitelinks", {}).get("enwiki") or {}).get("url", "")}
        if q in series:
            r["eps"] = series[q]["eps"]
            r["y3"] = min(series[q]["years"]) if series[q]["years"] else 0
        for key, prop, *_ in SERVICES:
            v = _vals(e, prop)
            if v:
                r[key] = v[0]
        out.append(r)
    return out


def _short(text, limit=260):
    """About two sentences: whole sentences up to `limit` characters, never cut mid-sentence
    (a first sentence longer than `limit` is kept whole)."""
    text = re.sub(r"\s+", " ", (text or "")).strip()
    text = re.sub(r"\s*\([^()]*\)", "", text)          # drop parentheticals (pronunciations, dates, alt titles)
    if len(text) <= limit:
        return text
    # a sentence ends at . ! ? before a capital, but not after an initial ("Richard T. Jones") or a title
    sentences = re.split(r"(?<=[.!?])(?<!\b[A-Z]\.)(?<!\bJr\.)(?<!\bSr\.)(?<!\bDr\.)(?<!\bMr\.)(?<!\bMs\.)"
                         r"(?<!\bSt\.)(?<!\bvs\.)(?<!\bMrs\.)\s+(?=[A-Z0-9\"'“‘])", text)
    out = sentences[0]
    for nxt in sentences[1:]:
        if len(out) + 1 + len(nxt) > limit:
            break
        out += " " + nxt
    return out


def _wiki_meta(wiki_urls, https_get):
    """English Wikipedia article URL -> {poster, synopsis}: the lead image and the first sentences
    of the intro, 20 articles per request (the extracts limit)."""
    titles = {}
    for u in wiki_urls:
        titles[urllib.parse.unquote(u.rsplit("/wiki/", 1)[-1]).replace("_", " ")] = u
    names = list(titles)
    out = {}
    for i in range(0, len(names), 20):
        chunk = names[i:i + 20]
        url = ("https://en.wikipedia.org/w/api.php?action=query&format=json&prop=pageimages|extracts"
               "&piprop=thumbnail&pithumbsize=320&pilicense=any&pilimit=20"
               "&exintro=1&explaintext=1&exsentences=3&exlimit=20&redirects=1&titles="
               + urllib.parse.quote("|".join(chunk)))
        try:
            q = json.loads(_wm_get(url, https_get).decode("utf-8"))["query"]
        except RateLimited:
            raise
        except Exception:  # noqa: BLE001
            continue
        alias = {x["to"]: x["from"] for x in q.get("normalized", []) + q.get("redirects", [])}
        for p in q.get("pages", {}).values():
            t = p.get("title", "")
            while t not in titles and t in alias:
                t = alias[t]
            if t not in titles:
                continue
            src = ((p.get("thumbnail") or {}).get("source") or "").split("?")[0]
            if src.endswith(".webp") and "/thumb/" in src:
                src += ".png"                # Wikimedia renders thumbnails as PNG on request (Roku-safe)
            out[titles[t]] = {"poster": src, "synopsis": _short(p.get("extract", ""))}
    return out


def _commons(file_name):
    return "https://commons.wikimedia.org/wiki/Special:FilePath/" + urllib.parse.quote(file_name.replace(" ", "_")) + "?width=320"


def _enrich(items, https_get):
    """Fill posterSrc and synopsis: Wikipedia first, then Wikidata (film poster P3383, image P18,
    logo P154 on Wikimedia Commons; the item's short description as a last-resort synopsis)."""
    meta = _wiki_meta([i["wiki"] for i in items if i.get("wiki")], https_get)
    for it in items:
        m = meta.get(it.get("wiki"), {})
        if not it.get("posterSrc") and m.get("poster"):
            it["posterSrc"] = m["poster"]
        if m.get("synopsis"):
            it["synopsis"] = m["synopsis"]
    need = [i for i in items if not i.get("posterSrc") or not i.get("synopsis")]
    if need:
        ids = [i["id"] for i in need]
        ents = {}
        for k in range(0, len(ids), 50):
            j = _api({"action": "wbgetentities", "ids": "|".join(ids[k:k + 50]), "props": "claims|descriptions",
                      "languages": "en"}, https_get)
            ents.update(j.get("entities", {}))
        for it in need:
            e = ents.get(it["id"], {})
            if not it.get("posterSrc"):
                for prop in ("P3383", "P18", "P154"):
                    files = _vals(e, prop)
                    if files:
                        it["posterSrc"] = _commons(files[0])
                        break
            if not it.get("synopsis"):
                d = (e.get("descriptions", {}).get("en") or {}).get("value", "")
                if d:
                    it["synopsis"] = d[0].upper() + d[1:] + "."
    for it in items:
        it.setdefault("synopsis", "")
        it.setdefault("posterSrc", "")
    return items


ENRICHED = 5          # cache entries at a lower level get the missing details added in the background


def _label_clean(text, kind):
    """'science fiction film' -> 'Science fiction'; 'MPA rating R' / 'R (MPA)' -> 'R'."""
    t = (text or "").strip()
    if kind == "genre":
        t = re.sub(r"\s+(film|films|television series|TV series|series|fiction)$", "", t, flags=re.I).strip()
    else:
        t = re.sub(r"^(MPAA?|MPA|BBFC)\s*(film\s*)?(rating|certificate)?\s*", "", t, flags=re.I)
        t = re.sub(r"\s*\((MPAA?|MPA|BBFC)\)$", "", t, flags=re.I).strip()
        t = re.sub(r"\s+(certificate|rating)$", "", t, flags=re.I).strip()   # BBFC "12A certificate" -> "12A"
        if t.lower() in ("rejected", "refused", "not rated", "unrated", "nr", "exempt"):
            t = ""
    return t[:1].upper() + t[1:] if t else ""


def _details(items, https_get):
    """Runtime (P2047), age rating (MPA P1657, else BBFC P2629), genres (P136), director (P57) and
    cast (P161, in credited order when Wikidata has it) for each title, plus the IMDb score from the
    local IMDb ratings file when it is there. Missing values are simply left out."""
    ents = {}
    ids = [i["id"] for i in items]
    for k in range(0, len(ids), 50):
        j = _api({"action": "wbgetentities", "ids": "|".join(ids[k:k + 50]), "props": "claims"}, https_get)
        ents.update(j.get("entities", {}))
    need = set()
    raw = {}
    for it in items:
        e = ents.get(it["id"], {})
        claims = e.get("claims", {})
        mins = 0
        for c in claims.get("P2047", []):
            v = (c.get("mainsnak") or {}).get("datavalue", {}).get("value") or {}
            try:
                amount = float(v.get("amount", 0))
            except (TypeError, ValueError):
                continue
            unit = str(v.get("unit", "")).rsplit("/", 1)[-1]
            m = amount if unit == "Q7727" else amount / 60 if unit == "Q11574" else amount * 60 if unit == "Q25235" else 0
            if m > mins:
                mins = m
        cast = []
        for c in claims.get("P161", []):
            v = ((c.get("mainsnak") or {}).get("datavalue") or {}).get("value") or {}
            order = [q.get("datavalue", {}).get("value") for q in (c.get("qualifiers") or {}).get("P1545", [])]
            try:
                n = int(order[0]) if order and order[0] else 9999
            except ValueError:
                n = 9999
            if v.get("id"):
                cast.append((n, len(cast), v["id"]))
        cast = [q for _, _, q in sorted(cast)][:4]
        rating = (_vals(e, "P1657") or _vals(e, "P2629"))[:1]
        r = {"runtime": int(round(mins)), "rating": rating, "genres": _vals(e, "P136")[:4],
             "directors": _vals(e, "P57")[:2], "cast": cast}
        raw[it["id"]] = r
        need.update(rating + r["genres"] + r["directors"] + cast)
    labels = {}
    need = [q for q in need if isinstance(q, str) and q.startswith("Q")]
    for k in range(0, len(need), 50):
        j = _api({"action": "wbgetentities", "ids": "|".join(need[k:k + 50]), "props": "labels", "languages": "en"}, https_get)
        for q, ent in j.get("entities", {}).items():
            labels[q] = ((ent.get("labels") or {}).get("en") or {}).get("value", "")
    scores = {}
    try:
        import imdb_ratings                       # local import: imdb_ratings imports this module
        if os.path.exists(imdb_ratings.FILE):
            scores = imdb_ratings.ratings_for([i["imdb"] for i in items if i.get("imdb")])
    except Exception:  # noqa: BLE001  (no score is fine)
        scores = {}
    for it in items:
        r = raw.get(it["id"], {})
        it["runtime"] = r.get("runtime", 0)
        it["rating"] = next((_label_clean(labels.get(q), "rating") for q in r.get("rating", []) if labels.get(q)), "")
        genres = []
        for q in r.get("genres", []):
            g = _label_clean(labels.get(q), "genre")
            if g and g not in genres:
                genres.append(g)
        it["genres"] = genres[:3]
        it["directors"] = [labels[q] for q in r.get("directors", []) if labels.get(q)]
        it["cast"] = [labels[q] for q in r.get("cast", []) if labels.get(q)]
        sc = scores.get(it.get("imdb", ""))
        it["imdbRating"] = f"{sc[0]:.1f}" if sc else ""
    return items


def _tmdb_ratings(items, https_get):
    """Age ratings from TMDB for titles Wikidata has none for (only when a TMDB key is set up; see
    tmdb.py). Each title is asked once. Returns True when the pass ran, False without a usable key."""
    import tmdb
    if not tmdb.key():
        return False
    todo = [i for i in items if not i.get("rating") and not i.get("tmdbChecked")]
    ents = {}
    ids = [i["id"] for i in todo]
    for k in range(0, len(ids), 50):
        j = _api({"action": "wbgetentities", "ids": "|".join(ids[k:k + 50]), "props": "claims"}, https_get)
        ents.update(j.get("entities", {}))
    for it in todo:
        e = ents.get(it["id"], {})
        movie, tv = _vals(e, "P4947"), _vals(e, "P4983")
        try:
            if movie and str(movie[0]).isdigit():
                it["rating"] = _label_clean(tmdb.rating("movie", movie[0], https_get), "rating")
            elif tv and str(tv[0]).isdigit():
                it["rating"] = _label_clean(tmdb.rating("tv", tv[0], https_get), "rating")
        except tmdb.KeyRejected:
            return False
        except Exception:  # noqa: BLE001  (one title failing leaves it unrated; it is asked again next pass)
            continue
        if it.get("rating"):
            it["ratingSource"] = "tmdb"
        it["tmdbChecked"] = True
    return True


def _tmdb_behind(c):
    """A cached person whose titles haven't been through TMDB yet (and a key is set up)."""
    import tmdb
    return bool(c) and not c.get("tmdb") and bool(tmdb.key())


def _build(name, https_get, prop=DIRECTOR):
    rows = _works(name, https_get, prop)
    # Several people can share a name: keep the one with the most credits.
    tally = {}
    for r in rows:
        tally[r["d"]] = tally.get(r["d"], 0) + 1
    if not tally:
        return {"name": name, "wikidata": "", "items": [], "fetched": time.time()}
    person = max(tally, key=tally.get)
    items = []
    for r in rows:
        if r["d"] != person:
            continue
        qid = _q(r["w"])
        types = r.get("types", "").split()
        eps = int(r.get("eps") or 0)
        kind = next((KINDS[t] for t in KINDS if t in types), "TV series" if eps else "Film")
        title = r.get("label") or urllib.parse.unquote((r.get("wiki") or "").rsplit("/", 1)[-1]).replace("_", " ") or qid
        services = []
        for key, _, sname, color, roku, pattern in SERVICES:
            sid = r.get(key)
            if sid:
                services.append({"id": key, "name": sname, "color": color, "rokuApp": roku,
                                 "contentId": sid, "url": pattern.format(id=urllib.parse.quote(sid, safe="/"))})
        year = r.get("year") or r.get("y2") or r.get("y3") or 0
        items.append({"id": qid, "title": title, "year": int(year), "kind": kind, "episodes": eps,
                      "imdb": r.get("imdbId", ""), "wiki": r.get("wiki", ""), "services": services})
    _enrich(items, https_get)
    _details(items, https_get)
    tmdb_done = _tmdb_ratings(items, https_get)
    _newest_first(items)
    label = ""
    try:
        label = (_entities([person], https_get).get(person, {}).get("labels", {}).get("en") or {}).get("value", "")
    except Exception:  # noqa: BLE001
        pass
    return {"name": name, "label": label or name, "role": prop, "wikidata": person, "items": items,
            "fetched": time.time(), "enriched": ENRICHED, "tmdb": tmdb_done}


def _newest_first(items):
    """Latest year first (titles without a year last), then by title."""
    items.sort(key=lambda i: (-(i.get("year") or -9999), i.get("title") or ""))


def filmography(name, https_get, refresh=False, prop=DIRECTOR):
    """Cached filmography for `name` (rebuilt weekly). Concurrent callers share one fetch."""
    key = _key(name, prop)
    with _lock:
        c = _load().get(key)
        if c and not refresh and time.time() - c.get("fetched", 0) < TTL:
            return c
        ev = _inflight.get(key)
        owner = ev is None
        if owner:
            ev = _inflight[key] = threading.Event()
    if not owner:
        ev.wait(60)
        with _lock:
            return _load().get(key) or {"name": name, "items": [], "error": "still loading"}
    try:
        data = _build(name, https_get, prop)
        with _lock:
            _load()[key] = data
            _save()
        return data
    except RateLimited:
        if c:
            return c
        return {"name": name, "items": [], "loading": True}
    except Exception as e:  # noqa: BLE001
        if c:
            return c
        return {"name": name, "items": [], "error": f"Couldn't reach Wikidata ({e.__class__.__name__})"}
    finally:
        with _lock:
            _inflight.pop(key, None)
        ev.set()


def _clean(title):
    """'The Elephant Man (1980 film)' -> 'The Elephant Man' (Wikipedia article names used as fallback labels)."""
    return re.sub(r"\s*\((?:\d{4} )?(?:[A-Za-z -]*film|TV series|miniseries|television series|web series)\)$", "", title or "")


def _match_catalog(item, titles):
    """Catalogue title this filmography entry corresponds to (fuzzy title + year within a year)."""
    want = _norm(_clean(item["title"]))
    best, score = None, 0.0
    for t in titles:
        ratio = difflib.SequenceMatcher(None, want, _norm(t.get("title"))).ratio()
        try:
            close = not item["year"] or abs(int(t.get("year") or 0) - item["year"]) <= 1
        except ValueError:
            close = True
        if close and ratio > score:
            best, score = t, ratio
    return best if score >= 0.86 else None


def public(data, titles, base):
    items = []
    for it in data.get("items", []):
        m = _match_catalog(it, titles)
        items.append({
            "id": it["id"], "title": _clean(it["title"]), "year": it["year"], "kind": it["kind"],
            "episodes": it.get("episodes", 0), "synopsis": it.get("synopsis", ""),
            "runtime": it.get("runtime", 0), "rating": _label_clean(it.get("rating", ""), "rating"), "imdb": it.get("imdbRating", ""),
            "genres": it.get("genres", []), "director": ", ".join(it.get("directors", [])), "cast": it.get("cast", []),
            "poster": f"{base}/dir/poster/{it['id']}.img" if it.get("posterSrc") else "",
            "services": it["services"],
            "nexusId": m["id"] if m else "", "nexusType": m.get("type", "movie") if m else "",
        })
    years = [i["year"] for i in items if i["year"]]
    return {"name": data.get("name", ""), "label": data.get("label") or data.get("name", ""),
            "wikidata": data.get("wikidata", ""), "error": data.get("error"),
            "loading": bool(data.get("loading")), "note": data.get("note", ""),
            "count": len(items), "inNexus": sum(1 for i in items if i["nexusId"]),
            "span": f"{min(years)}–{max(years)}" if years else "",
            "source": "Wikidata + Wikipedia · streaming ids from Wikidata (not region-checked)", "items": items}


def poster(qid, https_get):
    """(bytes, content type) for a filmography entry's cover, cached on disk."""
    if not re.fullmatch(r"Q\d{1,12}", qid or ""):
        return None, None
    os.makedirs(POSTER_DIR, exist_ok=True)
    for ext, ctype in (("jpg", "image/jpeg"), ("png", "image/png")):
        p = os.path.join(POSTER_DIR, f"{qid}.{ext}")
        if os.path.exists(p):
            with open(p, "rb") as f:
                return f.read(), ctype
    src = ""
    with _lock:
        for d in _load().values():
            for it in d.get("items", []):
                if it["id"] == qid:
                    src = it.get("posterSrc", "")
    if not src.startswith("https://"):
        return None, None
    data = _wm_get(src, https_get, timeout=15)
    ext, ctype = ("png", "image/png") if data[:4] == b"\x89PNG" else ("jpg", "image/jpeg")
    with open(os.path.join(POSTER_DIR, f"{qid}.{ext}"), "wb") as f:
        f.write(data)
    return data, ctype


_wanted = []           # directors the background worker still has to fetch
_worker = [None]


def _upgrade(name, https_get, prop=DIRECTOR):
    """Older cache entries: add synopses and retry missing artwork without rebuilding the filmography."""
    key = _key(name, prop)
    with _lock:
        c = _load().get(key)
        items = json.loads(json.dumps(c["items"])) if c else []
    for it in items:
        if not it.get("posterSrc"):
            it.pop("posterSrc", None)
    if c and c.get("enriched", 0) < 2:
        _enrich(items, https_get)
    elif c and c.get("enriched", 0) < 5:                     # synopses are re-cut on whole sentences
        _enrich(items, https_get)
    if not c or c.get("enriched", 0) < 3:
        _details(items, https_get)
    tmdb_done = _tmdb_ratings(items, https_get)
    with _lock:
        c = _load().get(key)
        if c:
            c["items"] = items
            c["enriched"] = ENRICHED
            c["tmdb"] = tmdb_done
            _save()
    return c


def _work(https_get):
    while True:
        with _lock:
            todo = [w for w in _wanted if not _fresh(_load().get(_key(*w)))]
            stale = [w for w in _wanted if _fresh(_load().get(_key(*w))) and
                     (_load()[_key(*w)].get("enriched", 0) < ENRICHED or _tmdb_behind(_load()[_key(*w)]))]
        if stale and not cooldown_left():
            try:
                _upgrade(stale[0][0], https_get, stale[0][1])
                _ensure_covers(https_get)
            except RateLimited:
                pass
            except Exception:  # noqa: BLE001  (don't loop on a broken entry; the weekly rebuild retries)
                with _lock:
                    c = _load().get(_key(*stale[0]))
                    if c:
                        c["enriched"] = ENRICHED
                        c["tmdb"] = True
            time.sleep(2)
            continue
        if not todo and not stale:
            return
        if cooldown_left():
            time.sleep(min(cooldown_left(), 30) + 1)
            continue
        r = filmography(todo[0][0], https_get, prop=todo[0][1])
        if r.get("error"):                    # not a rate limit: give up until the TV asks again
            with _lock:
                if todo[0] in _wanted:
                    _wanted.remove(todo[0])
        if _fresh(r):
            _ensure_covers(https_get)
        time.sleep(2)


_covers = [None]


def _covers_todo():
    with _lock:
        return [it["id"] for c in _load().values() for it in c.get("items", [])
                if it.get("posterSrc") and not _poster_file(it["id"]) and not it.get("posterFailed")]


def _cover_worker(https_get):
    """Download every missing cover to disk (so the TV never waits on Wikimedia), one at a time."""
    while True:
        todo = _covers_todo()
        if not todo:
            return
        for qid in todo:
            if cooldown_left("media"):
                time.sleep(cooldown_left("media") + 1)
            try:
                poster(qid, https_get)
            except RateLimited:
                break
            except Exception:  # noqa: BLE001  (broken file link: don't retry until the next rebuild)
                with _lock:
                    for c in _load().values():
                        for it in c.get("items", []):
                            if it["id"] == qid:
                                it["posterFailed"] = True


def _ensure_covers(https_get):
    w = _covers[0]
    if w is None or not w.is_alive():
        _covers[0] = threading.Thread(target=_cover_worker, args=(https_get,), name="director-covers", daemon=True)
        _covers[0].start()


def _poster_file(qid):
    for ext in ("jpg", "png"):
        p = os.path.join(POSTER_DIR, f"{qid}.{ext}")
        if os.path.exists(p):
            return p
    return ""


def _fresh(c):
    return bool(c) and time.time() - c.get("fetched", 0) < TTL


def _ensure_worker(https_get):
    w = _worker[0]
    if w is None or not w.is_alive():
        _worker[0] = threading.Thread(target=_work, args=(https_get,), name="directors", daemon=True)
        _worker[0].start()


def warm(names, https_get, prop=DIRECTOR):
    """Background: fill the cache for every catalogue director / actor, one at a time (rate-limit friendly)."""
    with _lock:
        _wanted.extend((n, prop) for n in names if (n, prop) not in _wanted)
    _ensure_covers(https_get)
    _ensure_worker(https_get)


def get(name, https_get, prop=DIRECTOR):
    """For the TV: the cached filmography, or {loading: True} while the worker fetches it."""
    w = (name, prop)
    with _lock:
        c = _load().get(_key(name, prop))
        behind = not _fresh(c) or c.get("enriched", 0) < ENRICHED or _tmdb_behind(c)
        if behind:
            if w in _wanted:
                _wanted.remove(w)
            _wanted.insert(0, w)             # the person on screen goes first
    if behind:
        _ensure_worker(https_get)
    if c:
        with _lock:
            _newest_first(c.get("items") or [])    # entries cached before newest-first was the order
        return c                             # possibly stale while it refreshes
    wait = cooldown_left()
    note = f"Wikidata asked us to slow down; retrying in about {wait // 60 + 1} min." if wait else ""
    return {"name": name, "items": [], "loading": True, "note": note}
