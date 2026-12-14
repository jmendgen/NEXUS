"""NEXUS Trailer+ — a programme guide of movie trailers (replaces Retro TV in the app).

Two kinds of channel share one guide:
  * current trailers from KinoCheck (api.kinocheck.com, free, no key for up to 1,000 requests a day).
    NEXUS never plays, downloads or relays these: the guide only lists them, and OK opens the trailer
    in the official YouTube app on the Roku (youtube.launch, the same hand-off as the Live section).
  * classic trailers from the Internet Archive, public domain only, played inside NEXUS like Retro TV
    (FastEngine), so they can carry ads.

Nothing refreshes on its own: the admin's "Fetch trailers" button (POST /api/admin/trailers/refresh)
replaces the whole list. Each slot is as long as its trailer; KinoCheck's API has no length, so it is
read once per trailer from the trailer's KinoCheck page (schema.org "duration") and cached.

"World Cinema & Arthouse" has no KinoCheck genre behind it. After each fetch, every film is looked up once on
Wikidata (CC0) by its IMDb id: a film whose original language isn't English is tagged "World Cinema", and one
released or made by an arthouse label (A24, Neon, Mubi, Sony Pictures Classics, ...) or listed as an art film
is tagged "Arthouse". The same lookup finds the film's English Wikipedia article, whose first sentences
(CC BY-SA, credited in the README and admin) are the synopsis on the Trailer+ screen. Everything is cached
with the trailers.

"For You" is built per viewer from the genres of the trailers they open (current) or watch at least
half of (classic), counted in db["trailerStats"][viewer][genre].
"""
import hashlib
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

import directors
import fast

KC_API = "https://api.kinocheck.com"
KC_PAGES = 6                  # /trailers/latest pages of 100 (about a year of English trailers)
KC_DOC_MAX_AGE = 2 * 365 * 86400
DEFAULT_LEN = 150.0           # when a trailer page gives no length
TRAILER_TYPES = {"Trailer", "Teaser Trailer", "International Trailer", "Final Trailer"}
PREMIERE_DAYS = 14

# KinoCheck names its genres in German, whatever the language of the trailer
GENRE_EN = {"Komödie": "Comedy", "Abenteuer": "Adventure", "Krimi": "Crime", "Familie": "Family",
            "Lovestory": "Romance", "Historie": "History", "Kriegsfilm": "War", "Dokumentarfilm": "Documentary",
            "Musik": "Music", "Biografie": "Biography", "Sci-Fi & Fantasy": "Science Fiction",
            "Action & Adventure": "Action"}

# World Cinema & Arthouse: tags looked up on Wikidata (see the module notes)
WORLD, ART = "World Cinema", "Arthouse"
WD_ANGLO = {"Q30", "Q145", "Q16", "Q408", "Q664", "Q27"}       # US, UK, Canada, Australia, New Zealand, Ireland
ART_LABELS = {"a24", "neon", "mubi", "sony pictures classics", "ifc films", "ifc", "sundance selects",
              "janus films",
              "the criterion collection", "magnolia pictures", "kino lorber", "oscilloscope", "oscilloscope laboratories",
              "utopia", "strand releasing", "music box films", "bleecker street", "curzon", "curzon artificial eye",
              "artificial eye", "film4", "film4 productions", "bfi", "british film institute", "picturehouse",
              "picturehouse entertainment", "greenwich entertainment",
              "killer films", "mk2", "mk2 films", "le pacte", "memento films", "wild bunch", "the match factory",
              "les films du losange", "pyramide films", "cohen media group", "film movement", "zeitgeist films"}
ART_GENRES = {"art film", "arthouse film", "art house film", "experimental film", "avant-garde film", "slow cinema"}
SYNOPSIS_MAX = 140          # about two lines on the Trailer+ screen; cut at a sentence end where possible
WD_RETRY = 7 * 86400          # films Wikidata didn't know yet are looked up again after a week

CLASSIC_QUERY = 'subject:(horror OR "sci fi" OR scifi OR "science fiction" OR monsters OR monster OR "alien invasions" OR ghosts OR zombies OR vampires)'

# Only trailers dated 1977 or earlier: US films before 1978 lost copyright without a notice, which most
# trailers never carried. The archive's licence field is set by uploaders, so a "public domain" label on a
# trailer for a 1980s film isn't trusted (about 130 dated trailers qualify; undated ones are left out).
CLASSIC_YEARS = [1900, 1977]

TRAILER_CHANNELS = [
    {"id": "foryou", "number": 1, "name": "For You", "color": "0xC8A45CFF", "source": "kinocheck", "foryou": True,
     "tagline": "Your most-watched genres"},
    {"id": "premieres", "number": 2, "name": "Premieres", "color": "0xE04A3FFF", "source": "kinocheck",
     "days": PREMIERE_DAYS, "tagline": f"Every trailer from the last {PREMIERE_DAYS} days"},
    {"id": "action", "number": 3, "name": "Action & Heroes", "color": "0xB4553CFF", "source": "kinocheck",
     "genres": ["Action", "Superhero", "Adventure"]},
    {"id": "thrills", "number": 4, "name": "Thrills & Crime", "color": "0x46637FFF", "source": "kinocheck",
     "genres": ["Thriller", "Crime", "Mystery"]},
    {"id": "fright", "number": 5, "name": "Fright Night", "color": "0x6E3B5EFF", "source": "kinocheck",
     "genres": ["Horror"]},
    {"id": "scifi", "number": 6, "name": "Sci-Fi & Fantasy", "color": "0x5E8C8AFF", "source": "kinocheck",
     "genres": ["Science Fiction", "Fantasy"]},
    {"id": "comedy", "number": 7, "name": "Comedy", "color": "0xD9822BFF", "source": "kinocheck",
     "genres": ["Comedy"]},
    {"id": "drama", "number": 8, "name": "Drama & True Stories", "color": "0x8A7F5AFF", "source": "kinocheck",
     "genres": ["Drama", "History", "Biography", "War", "Romance"]},
    {"id": "family", "number": 9, "name": "Family & Animation", "color": "0x7A7A52FF", "source": "kinocheck",
     "genres": ["Animation", "Family"]},
    {"id": "docs", "number": 10, "name": "Documentary", "color": "0x6F8F6AFF", "source": "kinocheck",
     "genres": ["Documentary"], "kinds": ["movie", "show"]},
    {"id": "world", "number": 11, "name": "World Cinema & Arthouse", "color": "0x2F6F8FFF", "source": "kinocheck",
     "genres": ["World Cinema", "Arthouse"], "tagline": "Films not in English, and arthouse labels"},
    {"id": "series", "number": 12, "name": "Coming to Series", "color": "0x9A6A8AFF", "source": "kinocheck",
     "kinds": ["show"]},
    {"id": "creature", "number": 13, "name": "Creature Feature", "color": "0x4F6B3AFF", "source": "archive",
     "collections": ["movie_trailers"], "query": CLASSIC_QUERY, "years": CLASSIC_YEARS, "minLength": 20, "maxLength": 600,
     "items": 120, "perShow": 2, "genres": ["Horror", "Science Fiction"], "tagline": "Classic trailers · public domain"},
    {"id": "golden", "number": 14, "name": "Golden Age", "color": "0xA8843AFF", "source": "archive",
     "collections": ["movie_trailers"], "query": "mediatype:movies AND NOT " + CLASSIC_QUERY, "years": CLASSIC_YEARS, "minLength": 20, "maxLength": 600,
     "items": 120, "perShow": 2, "genres": ["Drama", "Comedy"], "tagline": "Classic trailers · public domain"},
]


KEEP_CAPS = {"TV", "UK", "US", "USA", "FBI", "CIA", "NASA", "DC", "AI", "UFO", "II", "III", "IV", "VI", "VII", "VIII",
             "IX", "XI", "XII", "XL", "MCU", "NYC", "WWII", "WWE", "NFL", "NBA", "SAS", "FTX", "BBC", "HBO"}


def _movie_title(t):
    """'VISITATION Official Trailer (2027) Olivia Cooke' -> ('Visitation', 'Official Trailer (2027)')."""
    t = re.sub(r"\s+", " ", str(t or "")).strip()
    m = re.match(r"^(.*?)\s+((?:Official\s+|Final\s+|International\s+|New\s+|Teaser\s+|Main\s+)*(?:Trailer|Teaser)\b.*)$", t, re.I)
    name, label = (m.group(1), m.group(2)) if m else (t, "Trailer")
    label = re.sub(r"\)\s+.*$", ")", label)               # drop the cast names after the year
    name = name.strip(" -:|")
    # KinoCheck writes the film's name in capitals ("THE HUNGER GAMES: Sunrise on the Reaping"): title-case
    # every all-capital word except acronyms and Roman numerals
    small = {"a", "an", "and", "at", "for", "in", "of", "on", "or", "the", "to", "vs"}
    out = []
    for i, w in enumerate(name.split(" ")):
        core = re.sub(r"[^A-Za-z]", "", w)
        if len(core) >= 2 and core.isupper() and core not in KEEP_CAPS:
            lw = w.lower()
            after_colon = bool(out) and (out[-1].endswith(":") or out[-1] in ("-", "–"))
            w = lw if (i and lw in small and not after_colon) else re.sub(r"(^|[-/.])([a-z])", lambda x: x.group(1) + x.group(2).upper(), lw)
        out.append(w)
    name = " ".join(out)
    return name[:80] or t[:80], label[:60]


def _classic_title(t):
    """'DINNER AT EIGHT trailer' / 'Fort Apache trailer.' -> 'Dinner at Eight'."""
    t = re.sub(r"\b(original\s+|theatrical\s+|re-?release\s+)?(trailers?|teaser|preview)\b\.?", " ", str(t or ""), flags=re.I)
    # run-together words: 'AdventuresofDon' -> 'Adventures of Don'
    t = re.sub(r"(?<!\bM)(?<!\bMa)([a-z])(of|the|and)?([A-Z])", lambda m: m.group(1) + (" " + m.group(2) if m.group(2) else "") + " " + m.group(3), t)
    t = re.sub(r"\s+", " ", t).strip(" -_.:,")
    if t.isupper() or t.islower():
        small = {"a", "an", "and", "at", "for", "in", "of", "on", "or", "the", "to", "vs"}
        words = t.lower().split(" ")
        t = " ".join(w if (i and w in small) else w[:1].upper() + w[1:] for i, w in enumerate(words))
    return t[:80]


def _iso_secs(s):
    m = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", s or "")
    if not m:
        return 0
    h, mi, se = (int(x or 0) for x in m.groups())
    return h * 3600 + mi * 60 + se


def _trim_synopsis(text, limit=SYNOPSIS_MAX):
    """About two lines: whole sentences if they fit, else cut at a word with "…". A full stop after an
    initial or a short abbreviation ("T. J.", "Dr.", "U.S.") doesn't end a sentence."""
    text = re.sub(r"\s*\([^()]*\)", "", re.sub(r"\s+", " ", text or "")).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit + 1]
    ends = [m.end() for m in re.finditer(r"[.!?](?= )", cut)
            if not re.search(r"(?:^|[\s.])(?:[A-Z]|Dr|Mr|Mrs|Ms|St|Jr|Sr|vs)\.$", cut[:m.end()])]
    if ends and ends[-1] > limit * 0.45:
        return cut[:ends[-1]]
    return cut[:cut.rfind(" ")].rstrip(",;:") + "…"


class TrailerEngine(fast.FastEngine):
    def __init__(self, db, https_get, cache_path):
        super().__init__(db, https_get, cache_path, key="trailers", defaults=TRAILER_CHANNELS)
        self.fetching = False
        self.fetch_error = ""

    # ------------------------------------------------------------------ channels
    def channel(self, cid):
        if cid.startswith("foryou."):
            base = super().channel("foryou")
            return dict(base, id=cid) if base else None
        return super().channel(cid)

    def is_youtube(self, cid):
        ch = self.channel(cid) or {}
        return ch.get("source") == "kinocheck"

    # ------------------------------------------------------------------ KinoCheck
    def _kc(self, path):
        return self._get_json(KC_API + path)

    def _kc_items(self):
        items, seen = [], set()
        for page in range(1, KC_PAGES + 1):
            got = self._kc(f"/trailers/latest?limit=100&page={page}&language=en")
            rows = [v for k, v in got.items() if k.isdigit()] if isinstance(got, dict) else got
            items += rows
            if len(rows) < 100:
                break
        # documentaries are rare among the newest trailers: add the most popular recent ones
        try:
            got = self._kc("/trailers?limit=100&page=1&genres=Dokumentarfilm&language=en")
            rows = [v for k, v in got.items() if k.isdigit()] if isinstance(got, dict) else got
            cutoff = time.time() - KC_DOC_MAX_AGE
            for r in rows:
                try:
                    ts = datetime.fromisoformat(r.get("published", "")).timestamp()
                except ValueError:
                    ts = 0
                if ts >= cutoff:
                    items.append(r)
        except Exception as e:  # noqa: BLE001
            print(f"[trailers] documentary list: {e}")
        out = []
        for r in items:
            vid = r.get("youtube_video_id") or ""
            if not re.match(r"^[A-Za-z0-9_-]{11}$", vid) or vid in seen:
                continue
            if r.get("language") not in (None, "", "en"):
                continue
            if not (set(r.get("categories") or []) & TRAILER_TYPES):
                continue
            seen.add(vid)
            res = r.get("resource") or {}
            name, label = _movie_title(r.get("title"))
            try:
                pub = int(datetime.fromisoformat(r.get("published", "")).timestamp())
            except ValueError:
                pub = 0
            out.append({"kc": r.get("id"), "youtube": vid, "title": name, "label": label,
                        "genres": [GENRE_EN.get(g, g) for g in (r.get("genres") or [])],
                        "kind": res.get("type") or "movie", "imdb": res.get("imdb_id") or "",
                        "tmdb": res.get("tmdb_id") or 0, "published": pub, "views": int(r.get("views") or 0),
                        "page": r.get("url") or "", "thumb": r.get("thumbnail") or r.get("youtube_thumbnail") or ""})
        return out

    # ------------------------------------------------------------------ Wikidata tags (World Cinema & Arthouse)
    def _wd_lookup(self, imdbs):
        """{imdb id: {"world": bool, "art": bool, "t": time}} for the films Wikidata knows, 50 ids per request."""
        get = self.https_get
        found = directors._api({"action": "query", "list": "search", "srprop": "", "srlimit": 500,
                                "srsearch": "haswbstatement:" + "|".join("P345=" + x for x in imdbs)}, get)
        qids = [x["title"] for x in found["query"]["search"]]
        if not qids:
            return {}
        ents = directors._api({"action": "wbgetentities", "ids": "|".join(qids[:50]), "props": "claims|sitelinks",
                               "sitefilter": "enwiki"}, get)["entities"]

        def vals(e, prop):
            out = []
            for c in (e.get("claims") or {}).get(prop, []):
                v = (c.get("mainsnak") or {}).get("datavalue", {}).get("value")
                out.append(v.get("id") if isinstance(v, dict) else v)
            return [v for v in out if v]
        refs = sorted({q for e in ents.values() for p in ("P750", "P272", "P136", "P364") for q in vals(e, p)})
        labels = {}
        for i in range(0, len(refs), 50):
            got = directors._api({"action": "wbgetentities", "ids": "|".join(refs[i:i + 50]), "props": "labels",
                                  "languages": "en"}, get)["entities"]
            labels.update({q: re.sub(r"\s*\(.*\)$", "", ((e.get("labels") or {}).get("en") or {}).get("value", "")).lower()
                           for q, e in got.items()})
        out, now = {}, time.time()
        for e in ents.values():
            langs, lands = vals(e, "P364"), vals(e, "P495")
            english = any("english" in labels.get(q, "") for q in langs)     # also American/British English etc.
            world = (bool(langs) and not english) or (not langs and bool(lands) and not set(lands) & WD_ANGLO)
            art = any(labels.get(q) in ART_LABELS for q in vals(e, "P750") + vals(e, "P272")) or \
                any(labels.get(q) in ART_GENRES for q in vals(e, "P136"))
            wiki = (((e.get("sitelinks") or {}).get("enwiki") or {}).get("title") or "")
            for imdb in vals(e, "P345"):
                if imdb in imdbs:
                    out[imdb] = {"q": e.get("id"), "world": world, "art": art, "wiki": wiki, "t": now}
        return out

    def _wd_synopses(self, cache):
        """Fill "syn" (the first sentences of the English Wikipedia article) for cached films that have one."""
        todo = {k: v["wiki"] for k, v in cache.items() if v.get("wiki") and "syn" not in v}
        urls = {"https://en.wikipedia.org/wiki/" + t.replace(" ", "_"): k for k, t in todo.items()}
        names = list(urls)
        for i in range(0, len(names), 20):
            try:
                got = directors._wiki_meta(names[i:i + 20], self.https_get)
            except Exception as e:  # noqa: BLE001  (throttled: the rest waits for the next fetch)
                print(f"[trailers] Wikipedia synopses stopped: {e or type(e).__name__}")
                return
            for u in names[i:i + 20]:
                cache[urls[u]]["syn"] = (got.get(u) or {}).get("synopsis", "")

    def tag_wikidata(self, items):
        """Add the World Cinema / Arthouse genres to the films Wikidata says qualify (cached per IMDb id)."""
        with self.lock:
            cache = dict((self.pools.get("_wd") or {}).get("map") or {})
        now = time.time()
        def stale(c):                                       # never looked up, looked up before Wikipedia titles were kept,
            return c is None or (c.get("q") and "wiki" not in c) or \
                (not c.get("q") and now - c.get("t", 0) > WD_RETRY)     # or unknown to Wikidata a week ago
        todo = list(dict.fromkeys(it["imdb"] for it in items if it.get("imdb") and stale(cache.get(it["imdb"]))))
        for i in range(0, len(todo), 50):
            batch = todo[i:i + 50]
            try:
                got = self._wd_lookup(batch)
            except Exception as e:  # noqa: BLE001  (throttled or offline: the rest waits for the next fetch)
                print(f"[trailers] Wikidata lookup stopped: {e or type(e).__name__}")
                break
            for x in batch:
                cache[x] = got.get(x) or {"t": now}
        self._wd_synopses(cache)
        for it in items:
            tags = cache.get(it.get("imdb") or "") or {}
            it["genres"] = [g for g in it.get("genres") or [] if g not in (WORLD, ART)] + \
                ([WORLD] if tags.get("world") else []) + ([ART] if tags.get("art") else [])
            it["synopsis"] = tags.get("syn") or ""
        keep = {it.get("imdb") for it in items}
        with self.lock:
            self.pools["_wd"] = {"map": {k: v for k, v in cache.items() if k in keep}}
        return items

    def _length(self, page):
        try:
            with self.https_get(page, timeout=15, headers={"Accept": "text/html"}) as r:
                html = r.read().decode("utf-8", "replace")
            m = re.search(r'"duration"\s*:\s*"(PT[0-9HMS]+)"', html)
            return _iso_secs(m.group(1)) if m else 0
        except Exception:  # noqa: BLE001
            return 0

    def fetch_kinocheck(self):
        """Replace the current-trailer list (manual: the admin's Fetch trailers button)."""
        items = self._kc_items()
        with self.lock:
            lengths = dict((self.pools.get("_lengths") or {}).get("map") or {})
        todo = [it for it in items if it["youtube"] not in lengths and it["page"]]
        with ThreadPoolExecutor(4) as ex:                   # one page each, only for trailers not seen before
            for it, secs in zip(todo, ex.map(lambda it: self._length(it["page"]), todo)):
                lengths[it["youtube"]] = secs
        for it in items:
            secs = lengths.get(it["youtube"]) or 0
            it["duration"] = float(secs if 20 <= secs <= 900 else DEFAULT_LEN)
            it["exactLength"] = bool(20 <= secs <= 900)
        self.tag_wikidata(items)
        keep = {it["youtube"] for it in items}
        with self.lock:
            self.pools["_kinocheck"] = {"fetched": time.time(), "items": items}
            self.pools["_lengths"] = {"map": {k: v for k, v in lengths.items() if k in keep}}
        return items

    def _program(self, it):
        year = re.search(r"\((\d{4})\)", it.get("label") or "")
        show = (it.get("label") or "Trailer")
        if it.get("genres"):
            show += "  ·  " + ", ".join(it["genres"][:3])
        return {"title": it["title"], "show": show[:90], "duration": it["duration"], "youtube": it["youtube"],
                "kc": it.get("kc"), "genres": it.get("genres") or [], "kind": it.get("kind"), "imdb": it.get("imdb"),
                "year": int(year.group(1)) if year else 0, "url": f"https://www.youtube.com/watch?v={it['youtube']}",
                "item": it.get("kc") or it["youtube"], "license": "YouTube (opens in the YouTube app)", "format": "youtube"}

    def _select(self, ch, items):
        kinds = set(ch.get("kinds") or ["movie"])
        sel = [it for it in items if (it.get("kind") or "movie") in kinds]
        if ch.get("days"):
            cutoff = time.time() - ch["days"] * 86400
            sel = [it for it in items if it["published"] >= cutoff]
        if ch.get("genres"):
            want = set(ch["genres"])
            sel = [it for it in sel if want & set(it.get("genres") or [])]
        exclude = set(ch.get("exclude") or [])
        return [it for it in sel if it["youtube"] not in exclude and it.get("kc") not in exclude]

    def _resolve_item(self, ident, ch):
        out = super()._resolve_item(ident, ch)
        for p in out[:1]:                                   # one trailer per item
            p["title"] = _classic_title(p.get("show") or p["title"]) or p["title"]
            p["show"] = "Classic trailer"
            p["genres"] = list(ch.get("genres") or [])
        return out[:1]

    def build_pool(self, ch, force=False):
        if ch.get("source") != "kinocheck":
            # classic channels: keep what was fetched until the next manual fetch
            if not force and (self.pools.get(ch["id"]) or {}).get("programs"):
                return
            return super().build_pool(ch, force=True)
        if ch.get("foryou"):
            return                                          # built per viewer (for_viewer)
        with self.lock:
            items = (self.pools.get("_kinocheck") or {}).get("items") or []
            pool = [self._program(it) for it in self._select(ch, items)]
            self.pools[ch["id"]] = {"fetched": time.time(), "query": "kinocheck", "programs": pool}
            if items and not pool:
                self.errors[ch["id"]] = "no trailers in this genre right now"
            else:
                self.errors.pop(ch["id"], None)
            self._schedules = {k: v for k, v in self._schedules.items() if not k.startswith(ch["id"] + "|")}
            self._save()

    def warm(self, force=False):
        """Only fills channels that have nothing yet (first start); new trailers come from refresh()."""
        def run():
            if not (self.pools.get("_kinocheck") or {}).get("items"):
                self._fetch_all(classic=False)
            else:                                           # tags and synopses missing from an older fetch
                with self.lock:
                    items = [dict(it) for it in self.pools["_kinocheck"]["items"]]
                self.tag_wikidata(items)
                with self.lock:
                    self.pools["_kinocheck"] = dict(self.pools["_kinocheck"], items=items)
            for ch in self.channels():
                if not (self.pools.get(ch["id"]) or {}).get("programs") or ch.get("source") == "kinocheck":
                    self.build_pool(ch, False)
        threading.Thread(target=run, daemon=True).start()

    def _fetch_all(self, classic=True, cid=None):
        self.fetching = True
        try:
            if cid is None or self.is_youtube(cid):
                try:
                    self.fetch_kinocheck()
                    self.fetch_error = ""
                except Exception as e:  # noqa: BLE001
                    self.fetch_error = str(e)
                    print(f"[trailers] KinoCheck fetch failed: {e}")
            with self.lock:
                self.pools = {k: v for k, v in self.pools.items() if not k.startswith("foryou.")}
            for ch in self.channels():
                if cid and ch["id"] != cid and not (self.is_youtube(cid) and ch.get("source") == "kinocheck"):
                    continue
                if ch.get("source") == "kinocheck" or classic:
                    self.build_pool(ch, force=True)
        finally:
            self.fetching = False

    def refresh(self, cid=None):
        threading.Thread(target=self._fetch_all, kwargs={"classic": True, "cid": cid}, daemon=True).start()

    # ------------------------------------------------------------------ For You
    def top_genres(self, viewer, n=3):
        stats = (self.db.data.get("trailerStats") or {}).get(viewer) or {}
        return [g for g, c in sorted(stats.items(), key=lambda kv: -kv[1]) if c > 0][:n]

    def for_viewer(self, viewer):
        """Channel id of this viewer's For You line-up (built on demand, rebuilt when their top genres change)."""
        genres = self.top_genres(viewer) if viewer else []
        tag = hashlib.sha1(("|".join(genres) + "|" + (viewer or "")).encode()).hexdigest()[:8]
        cid = f"foryou.{tag}"
        with self.lock:
            items = (self.pools.get("_kinocheck") or {}).get("items") or []
            stamp = (self.pools.get("_kinocheck") or {}).get("fetched")
            cur = self.pools.get(cid)
            if cur and cur.get("stamp") == stamp:
                return cid
            movies = [it for it in items if (it.get("kind") or "movie") == "movie"]
            if genres:
                sel = [it for it in movies if set(genres) & set(it.get("genres") or [])]
            else:                                           # no history yet: the most-viewed new trailers
                sel = sorted(movies, key=lambda it: -it.get("views", 0))[:40]
            self.pools[cid] = {"fetched": time.time(), "stamp": stamp, "query": "foryou", "genres": genres,
                               "programs": [self._program(it) for it in sel]}
            self._schedules = {k: v for k, v in self._schedules.items() if not k.startswith(cid + "|")}
        return cid

    def record_watch(self, viewer, cid, start):
        """A trailer was opened in YouTube, or half a classic trailer was watched: count its genres."""
        if not viewer:
            return None
        prog = next((p for p in self.programmes_between(cid, start - 1, start + 1) if p["start"] == int(start)), None)
        if not prog:
            return None
        self.record_genres(viewer, prog.get("genres") or (self.channel(cid) or {}).get("genres") or [])
        return prog

    def status(self, cid):
        st = super().status(cid)
        if cid == "foryou" or cid.startswith("foryou."):
            st["building"] = self.fetching
        st["fetching"] = self.fetching
        return st

    def summary(self):
        kc = self.pools.get("_kinocheck") or {}
        items = kc.get("items") or []
        return {"fetched": int(kc.get("fetched") or 0), "trailers": len(items),
                "exactLengths": sum(1 for it in items if it.get("exactLength")),
                "fetching": self.fetching, "error": self.fetch_error}

    def find_program(self, cid, start):
        return next((p for p in self.programmes_between(cid, start - 1, start + 1) if p["start"] == int(start)), None)


    # ------------------------------------------------------------------ rows screen
    ROW_MAX = 24

    def _card(self, it):
        """A current (YouTube) trailer as a card on the rows screen."""
        year = re.search(r"\((\d{4})\)", it.get("label") or "")
        return {"key": it.get("kc") or it["youtube"], "youtube": it["youtube"], "title": it["title"],
                "label": it.get("label") or "Trailer", "genres": (it.get("genres") or [])[:3],
                "duration": int(it.get("duration") or DEFAULT_LEN), "year": int(year.group(1)) if year else 0,
                "kind": it.get("kind") or "movie", "published": it.get("published") or 0,
                "synopsis": _trim_synopsis(it.get("synopsis") or ""),
                "thumb": "/trl/thumb/" + (it.get("kc") or it["youtube"]) + ".jpg"}

    def _classic_card(self, p, cid):
        return {"key": p["item"], "title": p["title"], "label": "Classic trailer · plays here",
                "genres": (p.get("genres") or [])[:3], "duration": int(p.get("duration") or 0), "year": 0,
                "kind": "classic", "classic": {"channel": cid, "item": p["item"]},
                "thumb": "/trl/thumb/ia." + p["item"] + ".jpg"}

    def kc_item(self, key):
        items = (self.pools.get("_kinocheck") or {}).get("items") or []
        return next((it for it in items if key in (it.get("kc"), it["youtube"])), None)

    def classic_program(self, cid, ident):
        return next((dict(p) for p in (self.pools.get(cid) or {}).get("programs") or [] if p.get("item") == ident), None)

    def thumb_url(self, key):
        """Source image for /trl/thumb/<key>.jpg: KinoCheck's thumbnail, or the Internet Archive item image."""
        if key.startswith("ia."):
            ident = key[3:]
            if any(self.classic_program(c["id"], ident) for c in self.channels() if c.get("source") != "kinocheck"):
                return "https://archive.org/services/img/" + ident
            return None
        it = self.kc_item(key)
        return (it or {}).get("thumb") or None

    def rows(self, viewer, want=()):
        """Rows of cards: For You, Want to see, New this week, a row per genre channel, Series, Docs, Classics."""
        items = (self.pools.get("_kinocheck") or {}).get("items") or []
        newest = sorted(items, key=lambda it: -it.get("published", 0))
        out = []
        genres = self.top_genres(viewer) if viewer else []
        movies = [it for it in newest if (it.get("kind") or "movie") == "movie"]
        if genres:
            fy = [it for it in movies if set(genres) & set(it.get("genres") or [])]
            out.append({"id": "foryou", "title": "For you · because you watch " + " & ".join(genres[:2]), "items": fy})
        else:
            out.append({"id": "foryou", "title": "Popular new trailers",
                        "items": sorted(movies, key=lambda it: -it.get("views", 0))})
        if want:
            w = [it for it in (self.kc_item(k) for k in want) if it]
            if w:
                out.append({"id": "want", "title": "Want to see", "items": w})
        for ch in self.channels():
            if ch.get("source") != "kinocheck" or ch.get("foryou"):
                continue
            sel = [it for it in self._select(ch, newest)]
            title = {"premieres": "New this week"}.get(ch["id"], ch["name"])
            if sel:
                out.append({"id": ch["id"], "title": title, "items": sel})
        rows = [dict(r, items=[self._card(it) for it in r["items"][:self.ROW_MAX]]) for r in out]
        classics = []
        for ch in self.channels():
            if ch.get("source") == "kinocheck":
                continue
            classics += [self._classic_card(p, ch["id"]) for p in (self.pools.get(ch["id"]) or {}).get("programs") or []]
        if classics:
            seen, uniq = set(), []
            for c in classics:
                if c["key"] not in seen:
                    seen.add(c["key"])
                    uniq.append(c)
            rows.append({"id": "classics", "title": "Classics · public-domain trailers that play here",
                         "items": uniq[:self.ROW_MAX * 2]})
        rows = [r for r in rows if r["items"]]
        hero = None
        pool = [it for it in newest if it.get("published", 0) >= time.time() - PREMIERE_DAYS * 86400] or newest
        if pool:
            hero = self._card(max(pool[:60], key=lambda it: it.get("views", 0)))
        return {"hero": hero, "rows": rows, "genres": genres, "summary": self.summary()}

    def record_genres(self, viewer, genres, weight=1):
        if not viewer or not genres:
            return
        with self.db.lock:
            st = self.db.data.setdefault("trailerStats", {}).setdefault(viewer, {})
            for g in genres:
                st[g] = st.get(g, 0) + weight
            self.db.save()
