"""Age ratings from TMDB (The Movie Database) for titles that Wikidata has no rating for.

Wikidata gives each title's TMDB id (P4947 film, P4983 TV series), so nothing is matched by name.
  * films:     GET /3/movie/{id}/release_dates  -> the US certification (R, PG-13 ...), else the UK one
  * TV series: GET /3/tv/{id}/content_ratings   -> the US rating (TV-14, TV-MA ...), else the UK one

The key is your own free TMDB API key (themoviedb.org > Settings > API). Either the short "API Key"
or the long "API Read Access Token" works. It is read from a private file on this Mac, never from
db.json or the repo:

    mkdir -p ~/.config/nexus && pbpaste > ~/.config/nexus/tmdb-key && chmod 600 ~/.config/nexus/tmdb-key

TMDB's terms ask for a credit: "This product uses the TMDB API but is not endorsed or certified by TMDB."
(shown in NEXUS > Settings).
"""
import json
import os
import threading
import time
import urllib.error
import urllib.parse

KEY_FILE = os.path.expanduser("~/.config/nexus/tmdb-key")
API = "https://api.themoviedb.org/3"
GAP = 0.05                       # well under TMDB's request rate limit
COUNTRIES = ("US", "GB")

_lock = threading.Lock()
_last = [0.0]
_bad_key = [None]                # the key TMDB refused, so it isn't retried on every title


class KeyRejected(Exception):
    pass


def key():
    try:
        with open(KEY_FILE, encoding="utf-8") as f:
            k = f.read().strip()
    except OSError:
        return ""
    return "" if not k or k == _bad_key[0] else k


def _get(path, https_get):
    k = key()
    if not k:
        raise KeyRejected()
    url = API + path
    headers = {"Accept": "application/json"}
    if k.startswith("eyJ"):                       # v4 read access token
        headers["Authorization"] = "Bearer " + k
    else:                                         # v3 API key
        url += ("&" if "?" in url else "?") + "api_key=" + urllib.parse.quote(k)
    with _lock:
        wait = GAP - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        try:
            with https_get(url, timeout=15, headers=headers) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 401:
                _bad_key[0] = k
                print("  [tmdb] the API key was refused (401); check ~/.config/nexus/tmdb-key", flush=True)
                raise KeyRejected() from None
            if e.code == 404:
                return {}
            raise
        finally:
            _last[0] = time.time()


def rating(kind, tmdb_id, https_get):
    """'movie' or 'tv' + TMDB id -> the US rating, else the UK one, else ''."""
    if kind == "movie":
        res = _get(f"/movie/{int(tmdb_id)}/release_dates", https_get).get("results") or []
        by = {r.get("iso_3166_1"): r.get("release_dates") or [] for r in res}
        for c in COUNTRIES:
            dates = by.get(c, [])
            # theatrical (3) first, then limited (2), then any other release with a certification
            for d in sorted(dates, key=lambda d: {3: 0, 2: 1}.get(d.get("type"), 2)):
                cert = (d.get("certification") or "").strip()
                if cert:
                    return cert
    else:
        res = _get(f"/tv/{int(tmdb_id)}/content_ratings", https_get).get("results") or []
        by = {r.get("iso_3166_1"): (r.get("rating") or "").strip() for r in res}
        for c in COUNTRIES:
            if by.get(c):
                return by[c]
    return ""
