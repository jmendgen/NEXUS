"""ARD Live: German public TV channels in Nexus TV's "ARD Live" guide section (personal use only).

The channels live in db.json -> nexustvLive.channels (git-ignored, never in the seed or the repo):
    {id, number, name, color, logo, streamUrl, ardId, geo, enabled}
  * streamUrl  ARD's own HLS stream; the Roku plays it straight from ARD (NEXUS never copies it)
  * ardId      the ARD Mediathek livestream id, used for ARD's public now/next feed
  * logo       a PNG under cdn/media/images/ard/ (also git-ignored: ARD's trademarks)
  * geo        "partly": ARD blanks some programmes outside Germany (films, sport);
               "de": ARD usually only streams the channel inside Germany. These are listed anyway, because
               ARD opens them up from time to time; available() says whether the stream is reachable now.

The guide comes from ARD's programme feed (programm-api.ard.de/nownext), the one ardmediathek.de/live
uses. It is fetched per channel, cached for a few minutes and refreshed in the background, so the
guide never waits on ARD for more than the first load.
"""
import json
import threading
import time
from datetime import datetime

FEED = "https://programm-api.ard.de/nownext/api/channel?channel={id}&pastHours=4&futureEvents=14"
TTL = 300                      # seconds a channel's line-up is kept before it is fetched again
KEY = "nexustvLive"

_cache = {}                    # ardId -> (fetched_at, [programmes])
_busy = set()
_lock = threading.Lock()


def channels(db):
    cfg = db.data.get(KEY) or {}
    return sorted([c for c in cfg.get("channels", []) if c.get("enabled", True) and c.get("streamUrl")],
                  key=lambda c: c.get("number", 99))


def channel(db, cid):
    return next((c for c in channels(db) if c["id"] == cid), None)


def _epoch(s):
    try:
        return int(datetime.fromisoformat(s).timestamp())
    except (TypeError, ValueError):
        return None


def _fetch(ard_id, https_get):
    with https_get(FEED.format(id=ard_id), timeout=12, headers={"Accept": "application/json"}) as r:
        data = json.loads(r.read().decode("utf-8", "replace"))
    out = []
    for ev in data.get("events") or []:
        start = _epoch(ev.get("currentStartDate") or ev.get("startDate"))
        end = _epoch(ev.get("endDate"))
        t = ev.get("title") or {}
        if not start or not end or end <= start:
            continue
        out.append({"title": t.get("short") or t.get("long") or "ARD", "show": t.get("subTitle") or "",
                    "start": start, "end": end, "duration": end - start,
                    "synopsis": (ev.get("synopsis") or "")[:400]})
    out.sort(key=lambda p: p["start"])
    for a, b in zip(out, out[1:]):              # no overlaps: a programme ends where the next begins
        if a["end"] > b["start"]:
            a["end"] = b["start"]
            a["duration"] = a["end"] - a["start"]
    return out


def _refresh(ard_id, https_get):
    try:
        progs = _fetch(ard_id, https_get)
        with _lock:
            _cache[ard_id] = (time.time(), progs)
    except Exception as e:  # noqa: BLE001
        print(f"  [ardlive] guide for {ard_id[:24]}… failed: {e}", flush=True)
        with _lock:
            old = _cache.get(ard_id, (0, []))[1]
            _cache[ard_id] = (time.time() - TTL + 60, old)      # try again in a minute
    finally:
        with _lock:
            _busy.discard(ard_id)


def programmes(c, https_get, wait=True):
    """The channel's line-up from ARD. A stale line-up is returned at once and refreshed in the background;
    the very first load waits for ARD (up to its timeout) when wait is set."""
    ard_id = c.get("ardId", "")
    if not ard_id:
        return []
    with _lock:
        hit = _cache.get(ard_id)
        stale = hit is None or time.time() - hit[0] > TTL
        start = stale and ard_id not in _busy
        if start:
            _busy.add(ard_id)
    if start:
        t = threading.Thread(target=_refresh, args=(ard_id, https_get), daemon=True)
        t.start()
        if hit is None and wait:
            t.join(13)
    with _lock:
        return list(_cache.get(ard_id, (0, []))[1])


def warm(db, https_get):
    """Load every channel's line-up at the same time (start-up, and the first guide request)."""
    ts = [threading.Thread(target=programmes, args=(c, https_get), daemon=True) for c in channels(db)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(14)


def now_next(c, https_get, now=None):
    now = now or time.time()
    cur = nxt = None
    for p in programmes(c, https_get):
        if cur is None and p["start"] <= now < p["end"]:
            cur = p
        elif cur is not None and nxt is None:
            nxt = p
    return cur, nxt


# ---- is the stream reachable from here right now? (ARD refuses most regional channels outside Germany)
_avail = {}                    # channel id -> (checked_at, True / False)
_probing = set()
AVAIL_TTL = 300


def _probe(c, https_get):
    ok = False
    try:
        with https_get(c["streamUrl"], timeout=8, headers={"Accept": "*/*"}) as r:
            ok = b"#EXTM3U" in r.read(4096)
    except Exception:  # noqa: BLE001
        ok = False
    with _lock:
        _avail[c["id"]] = (time.time(), ok)
        _probing.discard(c["id"])


def available(c, https_get):
    """True / False from the last check (re-checked in the background every few minutes); None before the first."""
    with _lock:
        hit = _avail.get(c["id"])
        start = (hit is None or time.time() - hit[0] > AVAIL_TTL) and c["id"] not in _probing
        if start:
            _probing.add(c["id"])
    if start:
        threading.Thread(target=_probe, args=(c, https_get), daemon=True).start()
    return hit[1] if hit else None


def warm_available(db, https_get):
    ts = [threading.Thread(target=_probe, args=(c, https_get), daemon=True) for c in channels(db)]
    for c in channels(db):
        _probing.add(c["id"])
    for t in ts:
        t.start()
    for t in ts:
        t.join(9)
