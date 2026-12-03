"""IMDb ratings for the catalogue (admin: Titles tab -> "Update IMDb ratings").

Source: IMDb's official non-commercial dataset title.ratings.tsv.gz (https://datasets.imdbws.com/,
refreshed daily, licensed for personal non-commercial use). IMDb has no free API and its terms forbid
scraping its pages, so NEXUS only reads that file. It is kept in data/imdb/ (git-ignored) and
downloaded again when it is older than a day.

The file is keyed by IMDb id (tt...). A title's id is found, in this order:
  1. title["imdbId"] if set by hand in the admin (fixes any wrong match),
  2. the director filmographies NEXUS already caches from Wikidata (directors_cache.json), matching the
     title fuzzily (catalogue typos like "The Shinning") within the title's own director and +-1 year,
  3. a Wikidata search by title and year (property P345).

Each title then gets imdb (average rating, shown as "8.1/10" on the TV and read by the recommendation
agent), imdbVotes, imdbId and imdbUpdated. Titles that can't be matched are left unchanged and listed.
"""
import difflib
import gzip
import json
import os
import re
import threading
import time

import directors

HERE = os.path.dirname(os.path.abspath(__file__))
DIR = os.path.join(HERE, "data", "imdb")
FILE = os.path.join(DIR, "title.ratings.tsv.gz")
URL = "https://datasets.imdbws.com/title.ratings.tsv.gz"
MAX_AGE = 86400

_lock = threading.Lock()
_job = {"state": "idle"}


def status():
    with _lock:
        return dict(_job)


def _norm(s):
    s = re.sub(r"\((?:\d{4} )?(?:film|tv series|miniseries)\)", "", (s or "").lower())
    return re.sub(r"[^a-z0-9]", "", s)


def _close(a, b):
    a, b = _norm(a), _norm(b)
    return 1.0 if a == b else difflib.SequenceMatcher(None, a, b).ratio()


def _year_ok(want, got):
    try:
        return not want or not got or abs(int(want) - int(got)) <= 1
    except (TypeError, ValueError):
        return True


def dataset(https_get, force=False):
    """Path of a fresh copy of the ratings file (downloads it when missing or older than a day)."""
    os.makedirs(DIR, exist_ok=True)
    if force or not os.path.exists(FILE) or time.time() - os.path.getmtime(FILE) > MAX_AGE:
        tmp = FILE + ".part"
        with https_get(URL, timeout=120, headers={"Accept": "*/*"}) as r, open(tmp, "wb") as f:
            while True:
                chunk = r.read(1 << 16)
                if not chunk:
                    break
                f.write(chunk)
        with gzip.open(tmp, "rt", encoding="utf-8") as g:      # sanity check before replacing
            if not g.readline().startswith("tconst\taverageRating\tnumVotes"):
                raise RuntimeError("unexpected file format from IMDb datasets")
        os.replace(tmp, FILE)
    return FILE


def ratings_for(ids):
    """{tt-id: (rating, votes)} for the given ids, streamed from the dataset (about 1.6 M rows)."""
    want, out = set(ids), {}
    with gzip.open(FILE, "rt", encoding="utf-8") as g:
        next(g, None)
        for line in g:
            tid, _, rest = line.partition("\t")
            if tid in want:
                avg, _, votes = rest.strip().partition("\t")
                out[tid] = (float(avg), int(votes))
                if len(out) == len(want):
                    break
    return out


def _from_cache(t):
    """IMDb id from the cached Wikidata filmography of the title's own director(s)."""
    try:
        with open(directors.CACHE_FILE, encoding="utf-8") as f:
            cache = json.load(f)
    except (OSError, ValueError):
        return "", ""
    names = [n.strip().lower() for n in re.split(r",|&| and ", t.get("director") or "") if n.strip()]
    best, score, label = "", 0.0, ""
    for n in names:
        for it in (cache.get(n) or {}).get("items", []):
            if not it.get("imdb") or not _year_ok(t.get("year"), it.get("year")):
                continue
            r = _close(t.get("title"), it.get("title"))
            if r > score:
                best, score, label = it["imdb"], r, it.get("title", "")
    return (best, f"director filmography: {label}") if score >= 0.8 else ("", "")


def _from_wikidata(t, https_get):
    found = directors._api({"action": "wbsearchentities", "search": t.get("title", ""), "language": "en",
                            "type": "item", "limit": 7}, https_get)
    ents = directors._entities([x["id"] for x in found.get("search", [])], https_get)
    best, score, label = "", 0.0, ""
    for q, e in ents.items():
        if not any(k in directors.KINDS for k in directors._vals(e, "P31")):
            continue
        y = directors._year(e, "P577") or directors._year(e, "P580")
        imdb = (directors._vals(e, "P345") or [""])[0]
        if not imdb.startswith("tt") or not _year_ok(t.get("year"), y):
            continue
        name = (e.get("labels", {}).get("en") or {}).get("value", "")
        r = _close(t.get("title"), name)
        if r > score:
            best, score, label = imdb, r, f"{name} ({y})"
    return (best, f"Wikidata: {label}") if score >= 0.8 else ("", "")


def find_id(t, https_get):
    if re.fullmatch(r"tt\d{6,10}", str(t.get("imdbId") or "")):
        return t["imdbId"], "set by hand"
    tid, how = _from_cache(t)
    if tid:
        return tid, how
    try:
        return _from_wikidata(t, https_get)
    except Exception as e:  # noqa: BLE001 (rate limit, network)
        return "", f"Wikidata lookup failed: {e.__class__.__name__}"


def update(db, https_get, only=None):
    """Match every title (or `only` ids), read their ratings and store them on the titles."""
    path = dataset(https_get)
    titles = [t for t in db.data["titles"] if not only or t.get("id") in only]
    matched = {t["id"]: find_id(t, https_get) for t in titles}
    found = ratings_for({m[0] for m in matched.values() if m[0]})
    rows, now = [], int(time.time())
    with db.lock:
        for t in titles:
            imdb_id, how = matched[t["id"]]
            row = {"id": t["id"], "title": t.get("title"), "year": t.get("year"), "old": t.get("imdb", ""),
                   "imdbId": imdb_id, "how": how}
            if imdb_id and imdb_id in found:
                rating, votes = found[imdb_id]
                t.update(imdb=f"{rating:.1f}", imdbVotes=votes, imdbId=imdb_id, imdbUpdated=now)
                row.update(new=rating, votes=votes, status="updated")
            elif imdb_id:
                row["status"] = "no IMDb rating yet"
            else:
                row["status"] = "not matched: " + (how or "no confident match") + " (set its IMDb id by hand)"
            rows.append(row)
        db.save()
    return {"rows": rows, "dataset": time.strftime("%Y-%m-%d %H:%M", time.localtime(os.path.getmtime(path)))}


def start(db, https_get, only=None):
    with _lock:
        if _job.get("state") == "running":
            return dict(_job)
        _job.clear()
        _job.update(state="running", started=time.time())

    def run():
        try:
            res = update(db, https_get, only)
            out = dict(res, state="done")
            n = sum(r["status"] == "updated" for r in res["rows"])
            print(f"[imdb] {n}/{len(res['rows'])} titles updated (dataset {res['dataset']})", flush=True)
        except Exception as e:  # noqa: BLE001
            out = {"state": "error", "error": str(e)}
            print(f"[imdb] failed: {e}", flush=True)
        with _lock:
            _job.update(out, finished=time.time())

    threading.Thread(target=run, name="imdb", daemon=True).start()
    return status()
