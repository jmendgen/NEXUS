"""NEXUS Retro TV — FAST (free ad-supported streaming TV) channel engine.

* Content: public-domain / Creative-Commons video from the Internet Archive only
  (search is filtered on each item's licenseurl).
* Each channel has a theme query. The CDN resolves a pool of playable MP4 programmes
  (cached on disk for a week) and builds a deterministic 24-hour line-up per local day.
* /api/fast/...  endpoints in server.py expose channels, an EPG window and "tune"
  (current programme + offset so the viewer joins in progress, like broadcast TV).
"""
import json
import os
import random
import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

# public domain or Creative Commons, but never NonCommercial (these channels carry ads)
LICENSE_FILTER = "(licenseurl:*publicdomain* OR licenseurl:*creativecommons*) AND NOT licenseurl:*-nc*"
# Nexus TV (no ads): any Creative Commons licence, non-commercial ones included
LICENSE_CC_ANY = "(licenseurl:*publicdomain* OR licenseurl:*creativecommons*)"
UA = "NexusCDN/1.0 (personal media server; Internet Archive public-domain FAST channels)"
POOL_TTL = 7 * 86400
PREFERRED_FORMATS = ["h.264", "h.264 IA", "512Kb MPEG4", "MPEG4"]

DEFAULT_CHANNELS = [
    {"id": "western", "number": 1, "name": "Western Trail", "color": "0xB4553CFF",
     "collections": ["classic_tv"], "query": "western OR cowboy OR \"lone ranger\" OR bonanza OR \"cisco kid\" OR \"roy rogers\"",
     "minLength": 600, "maxLength": 5400},
    {"id": "comedy", "number": 2, "name": "Comedy Classics", "color": "0xC8A45CFF",
     "collections": ["classic_tv"], "query": "comedy OR sitcom OR lucy OR \"jack benny\" OR \"beverly hillbillies\" OR \"burns and allen\"",
     "minLength": 600, "maxLength": 3600},
    {"id": "mystery", "number": 3, "name": "Mystery & Detective", "color": "0x46637FFF",
     "collections": ["classic_tv"], "query": "detective OR mystery OR sherlock OR dragnet OR crime OR \"boston blackie\"",
     "minLength": 600, "maxLength": 3600},
    {"id": "gameshow", "number": 4, "name": "Game & Variety", "color": "0x7A7A52FF",
     "collections": ["classic_tv"], "query": "\"you bet your life\" OR \"game show\" OR quiz OR variety OR \"cavalcade of stars\"",
     "minLength": 600, "maxLength": 3600},
    {"id": "cartoons", "number": 5, "name": "Cartoon Matinee", "color": "0xD9822BFF",
     "collections": ["classic_cartoons", "animationandcartoons"], "query": "cartoon OR animation OR popeye OR fleischer OR \"looney\"",
     "minLength": 240, "maxLength": 2400},
    {"id": "scifi", "number": 6, "name": "Sci-Fi Serials", "color": "0x5E8C8AFF",
     "collections": ["classic_tv", "feature_films", "serials"], "query": "\"science fiction\" OR \"flash gordon\" OR \"space patrol\" OR \"captain video\" OR rocket OR \"outer space\"",
     "minLength": 600, "maxLength": 6000},
    {"id": "noir", "number": 7, "name": "Film Noir", "color": "0x3A3A3AFF",
     "collections": ["feature_films", "film_noir"], "query": "\"film noir\" OR noir",
     "minLength": 3000, "maxLength": 7800},
    {"id": "creature", "number": 8, "name": "Creature Features", "color": "0x6E3B5EFF",
     "collections": ["feature_films", "SciFi_Horror"], "query": "horror OR monster OR creature OR zombie OR vampire",
     "minLength": 3000, "maxLength": 7800},
    {"id": "commercials", "number": 9, "name": "Retro Commercials", "color": "0xA8543AFF",
     "collections": ["classic_tv_commercials"], "query": "commercial OR commercials OR ads",
     "minLength": 20, "maxLength": 3600, "items": 40, "perShow": 25},
    {"id": "educational", "number": 10, "name": "Educational Films", "color": "0x8A7F5AFF",
     "collections": ["prelinger"], "query": "educational OR \"social guidance\" OR science OR safety OR industrial",
     "minLength": 420, "maxLength": 3000},
]


WORLDTV_PART = 1800        # "recordings" channels: one long TV News Archive file split into 30-minute blocks


# Nexus TV: ten channels of computer & tech television from the Internet Archive collection
# "Computers & Technology Videos" (archive.org/details/computersandtechvideos), 1980s to 2010s.
# Streamed from archive.org without ads. "licence": "cc" accepts any Creative Commons licence
# (most of these shows are BY-NC-SA, fine without ads); "collection" trusts a collection the
# Internet Archive runs with the show's producer (Computer Chronicles, Net Cafe).
NEXUS_CHANNELS = [
    {"id": "chron80", "series": "Computer Chronicles", "number": 1, "name": "Chronicles '80s", "region": "1983–1989 · Computer Chronicles",
     "color": "0xD7263DFF", "collections": ["computerchronicles"], "licence": "collection",
     "years": [1983, 1989], "excludePrefix": "ar_", "minLength": 900, "maxLength": 2400, "items": 70, "perShow": 1},
    {"id": "chron90", "series": "Computer Chronicles", "number": 2, "name": "Chronicles '90s", "region": "1990–2002 · Computer Chronicles",
     "color": "0xC8A45CFF", "collections": ["computerchronicles"], "licence": "collection",
     "years": [1990, 2002], "excludePrefix": "ar_", "minLength": 900, "maxLength": 2400, "items": 70, "perShow": 1},
    {"id": "netcafe", "series": "Net Cafe", "number": 3, "name": "Net Cafe", "region": "1996–2002 · the early web",
     "color": "0x46637FFF", "collections": ["netcafe"], "licence": "collection",
     "minLength": 900, "maxLength": 2400, "items": 70, "perShow": 1},
    {"id": "bbs", "series": "Retro computing", "number": 4, "name": "Bulletin Board", "region": "1980s computing · BBS & Apple II",
     "color": "0x7A7A52FF", "collections": ["bbs_documentary", "kansasfest"], "licence": "cc",
     "minLength": 600, "maxLength": 5400, "items": 50, "perShow": 2},
    {"id": "dltv", "series": "DL.TV", "number": 5, "name": "DL.TV", "region": "2005–2009 · digital life",
     "color": "0x5E8C8AFF", "collections": ["dl-tv"], "licence": "cc",
     "minLength": 600, "maxLength": 5400, "items": 60, "perShow": 1},
    {"id": "cranky", "series": "Cranky Geeks", "number": 6, "name": "Cranky Geeks", "region": "2006–2010 · tech panel",
     "color": "0xD9822BFF", "collections": ["crankygeeks"], "licence": "cc",
     "minLength": 600, "maxLength": 5400, "items": 60, "perShow": 1},
    {"id": "digg", "series": "Diggnation", "number": 7, "name": "Diggnation", "region": "2005–2012 · web culture",
     "color": "0x2D5DA8FF", "collections": ["diggnationseries"], "licence": "cc",
     "minLength": 600, "maxLength": 5400, "items": 60, "perShow": 1},
    {"id": "hak5", "series": "Hak5", "number": 8, "name": "Hak5", "region": "2005–2013 · hacking & DIY",
     "color": "0x3E7C59FF", "collections": ["hak5show"], "licence": "cc",
     "minLength": 600, "maxLength": 5400, "items": 60, "perShow": 1},
    {"id": "benheck", "series": "The Ben Heck Show", "number": 9, "name": "Ben Heck Show", "region": "2010–2014 · hardware hacks",
     "color": "0xB4553CFF", "collections": ["benheckshow"], "licence": "cc",
     "minLength": 300, "maxLength": 3600, "items": 70, "perShow": 1},
    {"id": "tnt", "series": "Tech News Today", "number": 10, "name": "Tech News Today", "region": "2010–2016 · daily tech news",
     "color": "0x8A1538FF", "collections": ["tech-news-today"], "licence": "cc",
     "minLength": 900, "maxLength": 5400, "items": 60, "perShow": 1},
]


# NEXUS Radio: twenty stations built from 1980s and 1990s broadcasts in the Internet Archive
# "Old Time Radio" collection (archive.org/details/oldtimeradio). Each station groups series by
# title; music stations sit on the FM dial, talk on AM. Streamed from archive.org, no ads.
RADIO_YEARS = "(year:[1980 TO 1999] OR date:[1980-01-01 TO 1999-12-31])"
RADIO_CHANNELS = [
    # ---- music (FM)
    {"id": "tuna", "number": 1, "name": "Charlie Tuna", "band": "FM", "freq": "88.3", "kind": "music",
     "tagline": "Top 40 radio on AFRTS", "titles": ["Charlie Tuna"]},
    {"id": "wolfman", "number": 2, "name": "Wolfman Jack", "band": "FM", "freq": "90.1", "kind": "music",
     "tagline": "Rock & soul on American Forces Radio", "titles": ["American Forces Vietnam Network", "Wolfman Jack"]},
    {"id": "wfuv", "number": 3, "name": "WFUV Big Broadcast", "band": "FM", "freq": "90.7", "kind": "music",
     "tagline": "Big band, crooners & classic radio", "titles": ["WFUV"]},
    {"id": "kteq", "number": 4, "name": "KTEQ College FM", "band": "FM", "freq": "91.3", "kind": "music",
     "tagline": "Early-90s college radio", "titles": ["KTEQ-FM"]},
    {"id": "wave", "number": 5, "name": "The Wave", "band": "FM", "freq": "94.7", "kind": "music",
     "tagline": "Smooth jazz & station airchecks", "titles": ["Station Aircheck Archives", "Smooth Jazz Airchecks"]},
    {"id": "upstate", "number": 6, "name": "Upstate Hits", "band": "FM", "freq": "96.5", "kind": "music",
     "tagline": "Upstate New York airchecks, 1989", "titles": ["Upstate NY Airchecks"]},
    {"id": "country", "number": 7, "name": "Country Express", "band": "FM", "freq": "98.1", "kind": "music",
     "tagline": "Country music & the Louisiana Hayride", "titles": ["USA Country Express", "Louisiana Hayride", "Matt Monro"]},
    {"id": "concert", "number": 8, "name": "Concert Hall", "band": "FM", "freq": "102.5", "kind": "music",
     "tagline": "Symphony & new music from listener radio", "titles": ["Boston Symphony", "KPFA", "KPFK", "Compact Classics", "KOOP", "KZSU"]},
    {"id": "nostalgia", "number": 9, "name": "Golden Days", "band": "FM", "freq": "105.9", "kind": "music",
     "tagline": "Nostalgia DJs spin the golden age", "titles": ["Bud Carey", "Golden Days of Radio", "Same Time, Same Station",
                                                              "Glowing Dial", "When Radio Was", "Radio Classics", "Sunday Matinee"]},
    # ---- talk (AM)
    {"id": "wnbc", "number": 10, "name": "WNBC 66", "band": "AM", "freq": "660", "kind": "talk",
     "tagline": "Morning radio from New York", "titles": ["WNBC", "The Joy Boys", "Steve Allen Show", "Harvey Brinkle"]},
    {"id": "mutual", "number": 11, "name": "Mutual Theater", "band": "AM", "freq": "710", "kind": "talk",
     "tagline": "Mutual Radio Theater, 1980", "titles": ["Mutual Radio Theater"]},
    {"id": "artbell", "number": 12, "name": "Art Bell", "band": "AM", "freq": "720", "kind": "talk",
     "tagline": "Late-night talk from the high desert", "titles": ["Art Bell"]},
    {"id": "harvey", "number": 13, "name": "Paul Harvey", "band": "AM", "freq": "890", "kind": "talk",
     "tagline": "News, and the rest of the story", "titles": ["Paul Harvey"], "minLength": 60},
    {"id": "interviews", "number": 14, "name": "Talk Back", "band": "AM", "freq": "950", "kind": "talk",
     "tagline": "Interviews with radio's legends", "titles": ["Chuck Schaden Interviews", "Dave Siegel Interviews",
                                                             "John Dunning Interviews", "Bob Elson Interviews", "The American Showmen"]},
    {"id": "news", "number": 15, "name": "Newsline", "band": "AM", "freq": "1010", "kind": "talk",
     "tagline": "Speeches & headlines of the 80s", "titles": ["Ronald Reagan", "Historical News Radio", "History",
                                                              "All Things Considered", "Border Radio"]},
    {"id": "bradbury", "number": 16, "name": "Bradbury Hour", "band": "AM", "freq": "1150", "kind": "talk",
     "tagline": "Ray Bradbury on the radio", "titles": ["Ray Bradbury", "Bradbury Thirteen"]},
    {"id": "comedy", "number": 17, "name": "Laugh Line", "band": "AM", "freq": "1210", "kind": "talk",
     "tagline": "Bob & Ray, Dr. Science & BBC comedy", "titles": ["Ask Dr. Science", "In a Nutshell", "Bob and Ray", "Bob & Ray",
                                                                 "BBC Radio Comedy", "Mel Blanc Show", "Funny You Should Ask"], "minLength": 60},
    {"id": "mystery", "number": 18, "name": "Night Shadows", "band": "AM", "freq": "1340", "kind": "talk",
     "tagline": "Mystery & horror after midnight", "titles": ["Cape Cod Radio Mystery Theater", "Midnight", "Chet Chetter",
                                                              "Haunting Tales", "Black Museum", "Hayward Sanitarium", "BBC Radio horror"]},
    {"id": "scifi", "number": 19, "name": "Deep Space", "band": "AM", "freq": "1440", "kind": "talk",
     "tagline": "Science-fiction radio drama", "titles": ["A Canticle for Liebowitz", "Seeing Ear Theater", "Sci-Fi Radio",
                                                         "Blake's 7", "Doctor Who", "War Of The Worlds", "Moon Over Morocco"]},
    {"id": "sports", "number": 20, "name": "Sports Desk", "band": "AM", "freq": "1500", "kind": "talk",
     "tagline": "Big games & the Kentucky Derby", "titles": ["Horse Racing", "Football Games"], "minLength": 60},
]


def is_live(ch):
    """A live-stream station (source "stream"): the Roku plays the broadcaster's own stream directly, so there
    is no Internet Archive line-up, no CDN relay and nothing recorded. Kept in db.json only (personal use)."""
    return bool(ch) and ch.get("source") == "stream" and bool(ch.get("streamUrl"))


def default_config(channels=None):
    return {"channels": [dict(c, enabled=True, pin=[], exclude=[]) for c in (channels or DEFAULT_CHANNELS)]}


def _parse_length(v):
    if v is None:
        return 0.0
    s = str(v).strip()
    try:
        if ":" in s:
            secs = 0.0
            for p in s.split(":"):
                secs = secs * 60 + float(p)
            return secs
        return float(s)
    except ValueError:
        return 0.0


def _clean_title(name, item_title):
    """'TheCaseoftheBelligerentGhost' / 'enter_the_lone_ranger_512kb' -> readable titles."""
    base = os.path.splitext(os.path.basename(name))[0]
    base = re.sub(r"([._ -]?(ia|512kb|h264|mpeg4|sd|hq|dvd|xvid|divx))+$", "", base, flags=re.I)
    base = re.sub(r"[_.]+", " ", base)
    base = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", base)                    # split CamelCase
    base = re.sub(r"(?<=[a-z])(of|the|and|in|on|at|to|a)(?=[A-Z])", r" \1 ", base)
    base = re.sub(r"(?<=[a-z])(of|in|on|at|and|to)the(?=\s|$)", r" \1 the", base)   # 'Caseofthe' -> 'Case of the'
    base = re.sub(r"\s+", " ", base).strip(" -")
    if base and (base.islower() or base.isupper()):
        small = {"a", "an", "and", "at", "for", "in", "of", "on", "or", "the", "to", "vs"}
        words = base.lower().split(" ")
        base = " ".join(w if (i and w in small) else w[:1].upper() + w[1:] for i, w in enumerate(words))
    base = re.sub(r"\bs(\d{1,2})\s?e(\d{1,3})\b", lambda m: f"S{int(m.group(1)):02d}E{int(m.group(2)):02d}", base, flags=re.I)
    return base if len(base) > 3 else item_title


def _tidy(t):
    """'Diggnation--0003--2005-07-15--small' -> 'Diggnation 0003 2005-07-15'; leaves real titles alone."""
    t = re.sub(r"--(small|large|hd\d+p\d*|sd|h264.*)$", "", str(t), flags=re.I)
    return re.sub(r"\s*--\s*", " · ", t).strip() or str(t)


class FastEngine:
    def __init__(self, db, https_get, cache_path, key="fast", defaults=None, live_key=None):
        self.key = key
        self.live_key = live_key      # Radio: live-stream stations kept apart in db.data[live_key]["stations"]
        self.defaults = defaults or DEFAULT_CHANNELS
        self.db = db
        self.https_get = https_get
        self.cache_path = cache_path
        self.lock = threading.RLock()
        self.building = set()
        self.errors = {}
        self.pools = {}
        if os.path.exists(cache_path):
            try:
                with open(cache_path, encoding="utf-8") as f:
                    self.pools = json.load(f)
            except (OSError, json.JSONDecodeError):
                self.pools = {}
        self._schedules = {}

    # ------------------------------------------------------------------ config
    def channels(self):
        """Live stations first (their own list, personal use), then the archive stations."""
        cfg = self.db.data.setdefault(self.key, default_config(self.defaults))
        out = sorted([c for c in cfg["channels"] if c.get("enabled", True) and not is_live(c)], key=lambda c: c.get("number", 99))
        if self.live_key:
            live = self.db.data.setdefault(self.live_key, {"stations": []})["stations"]
            live = [dict(c, source="stream") for c in live if c.get("enabled", True) and c.get("streamUrl")]
            out = sorted(live, key=lambda c: c.get("number", 99)) + out
        return out

    def channel(self, cid):
        return next((c for c in self.channels() if c["id"] == cid), None)

    # ------------------------------------------------------------------ archive.org
    def _get_json(self, url):
        with self.https_get(url, timeout=25, headers={"User-Agent": UA, "Accept": "application/json"}) as r:
            return json.loads(r.read().decode("utf-8", "replace"))

    def _query(self, ch):
        if ch.get("recordings"):
            return "recordings:" + ",".join(ch["recordings"])
        if ch.get("titles"):
            names = " OR ".join('title:("' + t.replace('"', '') + '")' for t in ch["titles"])
            return f"collection:oldtimeradio AND {RADIO_YEARS} AND ({names})"
        cols = " OR ".join(f"collection:{c}" for c in ch.get("collections") or ["classic_tv"])
        lic = {"cc": " AND " + LICENSE_CC_ANY, "collection": ""}.get(ch.get("licence"), " AND " + LICENSE_FILTER)
        q = f"({cols}) AND mediatype:movies{lic}"
        if ch.get("years"):
            lo, hi = ch["years"]
            q += f" AND (date:[{lo}-01-01 TO {hi}-12-31] OR year:[{lo} TO {hi}])"
        if ch.get("excludePrefix"):
            q += f" AND NOT identifier:{ch['excludePrefix']}*"     # e.g. Arabic-subtitled duplicates
        if ch.get("query"):
            q += f" AND ({ch['query']})"
        return q

    def _search(self, ch, rows=150):
        params = urllib.parse.urlencode([("q", self._query(ch)), ("fl[]", "identifier"), ("fl[]", "title"),
                                         ("fl[]", "licenseurl"), ("rows", str(rows)), ("sort[]", "downloads desc"),
                                         ("output", "json")])
        docs = self._get_json("https://archive.org/advancedsearch.php?" + params)["response"]["docs"]
        exclude = set(ch.get("exclude") or [])
        return [d for d in docs if d["identifier"] not in exclude]

    def _resolve_item(self, ident, ch):
        """Playable MP4 programmes inside one archive item (series items hold many episodes)."""
        meta = self._get_json(f"https://archive.org/metadata/{urllib.parse.quote(ident)}")
        md = meta.get("metadata", {})
        lic = md.get("licenseurl", "")
        if isinstance(lic, list):
            lic = lic[0] if lic else ""
        mode = ch.get("licence")
        if mode == "cc":
            if "publicdomain" not in lic and "creativecommons" not in lic:
                return []                                     # double-check the licence on the item itself
        elif mode != "collection" and (("publicdomain" not in lic and "creativecommons" not in lic) or "-nc" in lic):
            return []
        if not lic and mode == "collection":
            lic = "Internet Archive collection (stream only)"
        item_title = md.get("title") if isinstance(md.get("title"), str) else ident
        files = [f for f in meta.get("files", []) if f.get("name", "").lower().endswith(".mp4")]
        # group derivatives of the same source, keep the best format
        best = {}
        for f in files:
            key = re.sub(r"(\.ia|\.512kb|_512kb)?\.mp4$", "", f["name"], flags=re.I).lower()
            rank = PREFERRED_FORMATS.index(f.get("format")) if f.get("format") in PREFERRED_FORMATS else 99
            if key not in best or rank < best[key][0]:
                best[key] = (rank, f)
        out = []
        # Nexus TV: one episode per item -> the item title is the episode name, the guide shows "Series · year"
        series = ch.get("series")
        year = str(md.get("date") or md.get("year") or "")[:4]
        single = len([1 for r, _ in best.values() if r != 99]) == 1
        for rank, f in best.values():
            length = _parse_length(f.get("length"))
            if rank == 99 or not (ch.get("minLength", 300) <= length <= ch.get("maxLength", 7200)):
                continue
            title = f.get("title") or _clean_title(f["name"], item_title)
            show = item_title
            if series:
                if single:
                    title = item_title
                show = series + (f" · {year}" if year.isdigit() else "")
            out.append({
                "title": _tidy(title)[:90],
                "show": show[:90],
                "duration": round(length, 1),
                "url": f"https://archive.org/download/{urllib.parse.quote(ident)}/{urllib.parse.quote(f['name'])}",
                "item": ident,
                "license": lic,
                "format": f.get("format", ""),
            })
        out.sort(key=lambda p: p["title"])
        return out

    def _resolve_recording(self, ident, ch):
        """One TV News Archive recording -> consecutive 30-minute blocks of the same public MP4."""
        meta = self._get_json(f"https://archive.org/metadata/{urllib.parse.quote(ident)}")
        md = meta.get("metadata", {})
        files = [f for f in meta.get("files", []) if f.get("name", "").lower().endswith(".mp4") and not f.get("private")]
        if not files:
            return []                                         # recording is no longer public
        f = files[0]
        length = _parse_length(f.get("length"))
        if length < 60:
            return []
        when = ""
        m = re.search(r":\s*([A-Z][a-z]{2})[a-z]* (\d+), (\d{4})", md.get("title", "") if isinstance(md.get("title"), str) else "")
        if m:
            when = f"Recorded {m.group(2)} {m.group(1)} {m.group(3)}"
        n = max(1, int(round(length / WORLDTV_PART)))
        part = length / n
        url = f"https://archive.org/download/{urllib.parse.quote(ident)}/{urllib.parse.quote(f['name'])}"
        out = []
        for k in range(n):
            title = ch.get("show") or ch["name"]
            if n > 1:
                title += f" {k + 1}/{n}"
            out.append({"title": title[:90], "show": when or ch["name"], "duration": round(part, 1),
                        "seek": round(k * part, 1), "fileDuration": round(length, 1), "url": url, "item": ident,
                        "license": "Internet Archive TV News Archive (stream only)", "format": f.get("format", "")})
        return out

    def build_pool(self, ch, force=False):
        if is_live(ch):
            return
        cid = ch["id"]
        with self.lock:
            cached = self.pools.get(cid)
            fresh = cached and time.time() - cached.get("fetched", 0) < POOL_TTL and cached.get("query") == self._query(ch)
            if (fresh and not force) or cid in self.building:
                return
            self.building.add(cid)
        try:
            if ch.get("recordings"):
                programs = []
                for ident in ch["recordings"]:
                    try:
                        programs.extend(self._resolve_recording(ident, ch))
                    except Exception as e:  # noqa: BLE001
                        print(f"[{self.key}] {cid} {ident}: {e}")
                with self.lock:
                    self.pools[cid] = {"fetched": time.time(), "query": self._query(ch), "programs": programs}
                    if programs:
                        self.errors.pop(cid, None)
                    else:
                        self.errors[cid] = "recording not available"
                    self._schedules = {k: v for k, v in self._schedules.items() if not k.startswith(cid + "|")}
                    self._save()
                return
            docs = self._search(ch)
            rng = random.Random(f"{cid}-{datetime.now():%Y-%W}")
            pins = [d for d in docs if d["identifier"] in set(ch.get("pin") or [])]
            pins += [{"identifier": p} for p in (ch.get("pin") or []) if p not in {d["identifier"] for d in docs}]
            rest = [d for d in docs if d not in pins]
            rng.shuffle(rest)
            chosen = (pins + rest)[:int(ch.get("items", 14))]
            programs = []
            with ThreadPoolExecutor(6) as ex:
                for res in ex.map(lambda d: self._safe_resolve(d["identifier"], ch), chosen):
                    # cap episodes per show so one long series doesn't take over the channel
                    rng.shuffle(res)
                    programs.extend(res[:int(ch.get("perShow", 12))])
            with self.lock:
                self.pools[cid] = {"fetched": time.time(), "query": self._query(ch), "programs": programs}
                self.errors.pop(cid, None)
                self._schedules = {k: v for k, v in self._schedules.items() if not k.startswith(cid + "|")}
                self._save()
        except Exception as e:  # noqa: BLE001
            self.errors[cid] = str(e)
            print(f"[{self.key}] {cid}: {e}")
        finally:
            with self.lock:
                self.building.discard(cid)

    def _resolve_audio(self, ident, ch):
        """MP3 programmes of one Old Time Radio item (some items hold several parts)."""
        meta = self._get_json(f"https://archive.org/metadata/{urllib.parse.quote(ident)}")
        md = meta.get("metadata", {})
        raw = md.get("title") or ident
        raw = raw[0] if isinstance(raw, list) else str(raw)
        date = str(md.get("date") or "")[:10]
        show, title = ch["name"], raw
        m = re.match(r"(.+?) ((19[89]\d)-\d\d-\d\d)\s*(.*)", raw)
        if m:
            show, date, title = m.group(1), m.group(2), (m.group(4) or m.group(1))
        lic = md.get("licenseurl", "")
        lic = (lic[0] if lic else "") if isinstance(lic, list) else lic
        files = [f for f in meta.get("files", []) if f.get("format") in ("VBR MP3", "MP3", "128Kbps MP3", "64Kbps MP3")
                 and not f.get("private")]
        best = {}
        for f in files:                                   # one MP3 per source recording
            key = re.sub(r"(_vbr|_64kb|_128kb)?\.mp3$", "", f["name"], flags=re.I).lower()
            if key not in best or f.get("format") == "VBR MP3":
                best[key] = f
        parts = sorted(best.values(), key=lambda f: f["name"])
        out = []
        for k, f in enumerate(parts):
            length = _parse_length(f.get("length"))
            if not (ch.get("minLength", 240) <= length <= ch.get("maxLength", 4 * 3600)):
                continue
            t = title if len(parts) == 1 else f"{title} · Part {k + 1}"
            out.append({"title": t[:90], "show": show[:60], "date": date, "duration": round(length, 1),
                        "url": f"https://archive.org/download/{urllib.parse.quote(ident)}/{urllib.parse.quote(f['name'])}",
                        "item": ident, "license": lic, "format": "mp3"})
        return out

    def allowed(self, url):
        """Only stream URLs that belong to a built pool (used by the CDN audio relay)."""
        with self.lock:
            return any(p["url"] == url for pool in self.pools.values() for p in pool.get("programs") or [])

    def _safe_resolve(self, ident, ch):
        try:
            if ch.get("titles"):
                return self._resolve_audio(ident, ch)
            return self._resolve_item(ident, ch)
        except Exception:  # noqa: BLE001
            return []

    def _save(self):
        tmp = self.cache_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.pools, f)
        os.replace(tmp, self.cache_path)

    def warm(self, force=False):
        """Build missing/stale pools in the background."""
        def run():
            for ch in self.channels():
                self.build_pool(ch, force)
        threading.Thread(target=run, daemon=True).start()

    def refresh(self, cid=None):
        targets = [self.channel(cid)] if cid else self.channels()
        def run():
            for ch in targets:
                if ch:
                    self.build_pool(ch, force=True)
        threading.Thread(target=run, daemon=True).start()

    # ------------------------------------------------------------------ schedule
    def schedule(self, cid, day):
        """Deterministic line-up for one local day: list of programmes with start/end epoch seconds."""
        key = f"{cid}|{day:%Y-%m-%d}"
        with self.lock:
            if key in self._schedules:
                return self._schedules[key]
            pool = (self.pools.get(cid) or {}).get("programs") or []
        if not pool:
            return []
        start = datetime(day.year, day.month, day.day).timestamp()
        end = start + 86400
        rng = random.Random(key)
        out, t, order = [], start, []
        ch = self.channel(cid) or {}
        while t < end:
            if not order:
                order = pool[:]
                if ch.get("recordings"):
                    order.reverse()                         # recordings play their parts in order, on a loop
                else:
                    rng.shuffle(order)
            p = order.pop()
            out.append(dict(p, start=int(t), end=int(min(t + p["duration"], end))))   # last show is cut at midnight
            t += p["duration"]
        with self.lock:
            self._schedules[key] = out
            if len(self._schedules) > 60:
                self._schedules.pop(next(iter(self._schedules)))
        return out

    def live_programme(self, ch, t0, t1, title="", show=""):
        """One open-ended block for a live station, aligned to the half hour so guides draw it cleanly."""
        start = int(t0 - t0 % 1800)
        end = int(t1 - t1 % 1800 + 1800)
        return {"title": title or ch.get("tagline") or "Live", "show": show or ch["name"], "start": start, "end": end,
                "duration": end - start, "url": ch["streamUrl"], "item": "", "license": "live broadcast",
                "format": "mp3", "live": True}

    def programmes_between(self, cid, t0, t1):
        ch = self.channel(cid)
        if is_live(ch):
            return [self.live_programme(ch, t0, t1)]
        days = {datetime.fromtimestamp(t0).date(), datetime.fromtimestamp(t1).date(),
                (datetime.fromtimestamp(t0) - timedelta(days=1)).date()}
        progs = []
        for d in sorted(days):
            progs.extend(self.schedule(cid, datetime(d.year, d.month, d.day)))
        progs.sort(key=lambda p: p["start"])
        # a programme that started yesterday may overlap today's first slot: drop overlaps
        out = []
        for p in progs:
            if out and p["start"] < out[-1]["end"]:
                continue
            if p["end"] > t0 and p["start"] < t1:
                out.append(p)
        return out

    def now_next(self, cid, now=None):
        now = now or time.time()
        progs = self.programmes_between(cid, now - 1, now + 4 * 3600)
        cur = next((p for p in progs if p["start"] <= now < p["end"]), None)
        nxt = next((p for p in progs if p["start"] >= (cur["end"] if cur else now)), None)
        return cur, nxt

    def status(self, cid):
        if is_live(self.channel(cid)):
            return {"programs": 1, "fetched": 0, "building": False, "error": "", "live": True}
        pool = (self.pools.get(cid) or {})
        return {"programs": len(pool.get("programs") or []), "fetched": int(pool.get("fetched") or 0),
                "building": cid in self.building, "error": self.errors.get(cid, "")}
