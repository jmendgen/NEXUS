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


def default_config():
    return {"channels": [dict(c, enabled=True, pin=[], exclude=[]) for c in DEFAULT_CHANNELS]}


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


class FastEngine:
    def __init__(self, db, https_get, cache_path):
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
        cfg = self.db.data.setdefault("fast", default_config())
        return sorted([c for c in cfg["channels"] if c.get("enabled", True)], key=lambda c: c.get("number", 99))

    def channel(self, cid):
        return next((c for c in self.channels() if c["id"] == cid), None)

    # ------------------------------------------------------------------ archive.org
    def _get_json(self, url):
        with self.https_get(url, timeout=25, headers={"User-Agent": UA, "Accept": "application/json"}) as r:
            return json.loads(r.read().decode("utf-8", "replace"))

    def _query(self, ch):
        cols = " OR ".join(f"collection:{c}" for c in ch.get("collections") or ["classic_tv"])
        q = f"({cols}) AND mediatype:movies AND {LICENSE_FILTER}"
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
        if ("publicdomain" not in lic and "creativecommons" not in lic) or "-nc" in lic:
            return []                                         # double-check the licence on the item itself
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
        for rank, f in best.values():
            length = _parse_length(f.get("length"))
            if rank == 99 or not (ch.get("minLength", 300) <= length <= ch.get("maxLength", 7200)):
                continue
            out.append({
                "title": (f.get("title") or _clean_title(f["name"], item_title))[:90],
                "show": item_title[:90],
                "duration": round(length, 1),
                "url": f"https://archive.org/download/{urllib.parse.quote(ident)}/{urllib.parse.quote(f['name'])}",
                "item": ident,
                "license": lic,
                "format": f.get("format", ""),
            })
        out.sort(key=lambda p: p["title"])
        return out

    def build_pool(self, ch, force=False):
        cid = ch["id"]
        with self.lock:
            cached = self.pools.get(cid)
            fresh = cached and time.time() - cached.get("fetched", 0) < POOL_TTL and cached.get("query") == self._query(ch)
            if (fresh and not force) or cid in self.building:
                return
            self.building.add(cid)
        try:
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
            print(f"[fast] {cid}: {e}")
        finally:
            with self.lock:
                self.building.discard(cid)

    def _safe_resolve(self, ident, ch):
        try:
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
        while t < end:
            if not order:
                order = pool[:]
                rng.shuffle(order)
            p = order.pop()
            out.append(dict(p, start=int(t), end=int(min(t + p["duration"], end))))   # last show is cut at midnight
            t += p["duration"]
        with self.lock:
            self._schedules[key] = out
            if len(self._schedules) > 60:
                self._schedules.pop(next(iter(self._schedules)))
        return out

    def programmes_between(self, cid, t0, t1):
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
        pool = (self.pools.get(cid) or {})
        return {"programs": len(pool.get("programs") or []), "fetched": int(pool.get("fetched") or 0),
                "building": cid in self.building, "error": self.errors.get(cid, "")}
