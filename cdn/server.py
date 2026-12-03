#!/usr/bin/env python3
"""
NEXUS CDN — a local origin/CDN for the NEXUS Roku VOD app.

Zero dependencies: Python 3.9+ standard library only (macOS ships python3).

Features
  * Serves VOD files, ads and artwork with HTTP Range support (Roku/Video node seeking)
  * Catalog / metadata JSON API consumed by the NEXUS app
  * Dynamic ad decisioning: per-request pre-roll and mid-roll ad pods
    (round-robin / weighted / random rotation, per-title overrides)
  * Standards endpoints (VAST 3.0 + VMAP 1.0) so Roku RAF or other players can use the same ads
  * Kick.com livestream resolver + optional HLS relay (proxy) for live channels
  * Admin web UI at /admin to edit metadata, upload videos/ads/artwork, and configure ads

Run:   python3 server.py            (defaults to 0.0.0.0:8787)
       python3 server.py --port 9000
"""
import argparse
import html
import collections
import ipaddress
import json
import mimetypes
import os
import random
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from xml.sax.saxutils import escape as xml_escape

import adrank
import compat
import hls
import imdb_ratings
import devperf
import handoff
import netmon as netmon_mod
import shaper as shaper_mod
import agent_connect
import agent_run
import fast
import trailers as trailers_mod
import kickchat
import radiolive
import tls
import mkv
import meter as meter_mod
import mcp_recs
import youtube
import directors
import roku_images
import trickplay
import music as music_mod

ROOT = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(ROOT, "data")
TRAILER_THUMBS = os.path.join(DATA_DIR, "trailer_thumbs")   # mirrored Trailer+ thumbnails (gitignored)
MEDIA_DIR = os.path.join(ROOT, "media")
ADMIN_DIR = os.path.join(ROOT, "admin")
DB_PATH = os.path.join(DATA_DIR, "db.json")
SEED_PATH = os.path.join(DATA_DIR, "seed.json")

UPLOAD_DIRS = {"video": "videos", "ad": "ads", "image": "images", "subtitle": "subtitles"}
CHUNK = 256 * 1024
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")

mimetypes.add_type("application/vnd.apple.mpegurl", ".m3u8")
mimetypes.add_type("video/mp2t", ".ts")
mimetypes.add_type("video/mp4", ".mp4")
mimetypes.add_type("video/mp4", ".m4v")
mimetypes.add_type("audio/mp4", ".m4a")
mimetypes.add_type("image/webp", ".webp")
mimetypes.add_type("text/plain", ".srt")
mimetypes.add_type("video/x-matroska", ".mkv")
mimetypes.add_type("video/webm", ".webm")
mimetypes.add_type("text/vtt", ".vtt")


# --------------------------------------------------------------------------- database
class DB:
    """Tiny JSON document store (single file, atomic writes, thread-safe)."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        if not os.path.exists(path):
            shutil.copyfile(SEED_PATH, path)
        with open(path, "r", encoding="utf-8") as f:
            self.data = json.load(f)
        self.data.setdefault("settings", {})
        self.data.setdefault("titles", [])
        self.data.setdefault("ads", [])
        self.data.setdefault("live", [])
        self.data.setdefault("youtube", [dict(e) for e in youtube.DEFAULTS])
        self.data.setdefault("stats", {"impressions": {}, "completes": {}, "plays": {}})
        self.data.setdefault("fast", fast.default_config())
        self.data.pop("news", None)                 # News TV was replaced by Nexus TV
        self.data.setdefault("nexustv", fast.default_config(fast.NEXUS_CHANNELS))
        prefixes = {c["id"]: c["excludePrefix"] for c in fast.NEXUS_CHANNELS if c.get("excludePrefix")}
        for c in self.data["nexustv"]["channels"]:          # configs saved before excludePrefix existed
            if c["id"] in prefixes and "excludePrefix" not in c:
                c["excludePrefix"] = prefixes[c["id"]]
        self.data.setdefault("radio", fast.default_config(fast.RADIO_CHANNELS))
        self.data.setdefault("trailers", fast.default_config(trailers_mod.TRAILER_CHANNELS))
        self.data.setdefault("trailerStats", {})          # viewer -> {genre: trailers opened/watched}
        self.data.setdefault("trailerWant", {})           # viewer -> [trailer keys marked Want to see]
        for c in self.data["trailers"]["channels"]:         # configs saved before the year limit existed
            if c.get("source") == "archive" and "years" not in c:
                c["years"] = list(trailers_mod.CLASSIC_YEARS)
        added = self.data.setdefault("trailersAdded", [])   # channels added to existing configs (once each)
        tch = self.data["trailers"]["channels"]
        if "world" not in added and not any(c["id"] == "world" for c in tch):
            new = next(dict(c, enabled=True, pin=[], exclude=[]) for c in trailers_mod.TRAILER_CHANNELS if c["id"] == "world")
            for c in tch:
                if c.get("number", 99) >= new["number"]:
                    c["number"] = c.get("number", 99) + 1
            at = next((i for i, c in enumerate(tch) if c.get("number", 99) > new["number"]), len(tch))
            tch.insert(at, new)
        if "world" not in added:
            added.append("world")
        self._rr = 0  # round-robin cursor

    def save(self):
        with self.lock:
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=2, ensure_ascii=False)
            os.replace(tmp, self.path)

    # helpers
    def title(self, tid):
        return next((t for t in self.data["titles"] if t.get("id") == tid), None)

    def live(self, lid):
        return next((l for l in self.data["live"] if l.get("id") == lid), None)

    def ad(self, aid):
        return next((a for a in self.data["ads"] if a.get("id") == aid), None)


db = None  # set in main()
kick = None  # kickchat.KickChat, set in main()
live_relay = radiolive.LiveRelay()   # live radio in pieces, for the BrightScript simulator only
_sim_clients = {}                    # client ip -> (checked at, is the BrightScript simulator)


def is_simulator(ip):
    hit = _sim_clients.get(ip)
    if hit and time.time() - hit[0] < 600:
        return hit[1]
    sim = handoff.simulator(ip)
    _sim_clients[ip] = (time.time(), sim)
    return sim
tv = None  # fast.FastEngine, set in main()
nexustv = None  # fast.FastEngine for Nexus TV (Internet Archive computers & tech TV), set in main()
radio = None  # fast.FastEngine for NEXUS Radio (Internet Archive oldtimeradio, 1980s-90s), set in main()
trl = None  # trailers.TrailerEngine for Trailer+ (KinoCheck + public-domain classic trailers), set in main()
CHANNEL_EXTRAS = ("region", "band", "freq", "kind", "tagline")
TRAILER_AD_MAX = 30   # Trailer+ classic channels: longest ad (seconds) before or between trailers
music = None  # music.Music, set in main()
meter = meter_mod.Meter()
netmon = netmon_mod.NetMonitor()
shaper = shaper_mod.Shaper()
netmon.limit_info = lambda ip: (shaper.limit_for(ip), shaper.changed_at)
viewers = None  # mcp_recs.Viewers, set in main()
recs_mcp = None  # mcp_recs.RecsMCP, set in main()
_media_info_cache = {}


def media_info(full):
    """Resolution / frame rate / codecs / average bitrate of a local video (cached by mtime)."""
    try:
        st = os.stat(full)
    except OSError:
        return None
    key = (full, st.st_mtime)
    if key in _media_info_cache:
        return _media_info_cache[key]
    info = None
    try:
        low = full.lower()
        if low.endswith((".mkv", ".webm")):
            p = mkv.probe(full)
            v = next((t for t in p["tracks"] if t["type"] == "video"), {})
            a = next((t for t in p["tracks"] if t["type"] == "audio"), {})
            fps = round(1e9 / v["defaultDuration"], 2) if v.get("defaultDuration") else None
            info = {"container": "Matroska", "width": v.get("width"), "height": v.get("height"), "fps": fps,
                    "video": v.get("codecName"), "audio": a.get("codecName"), "channels": a.get("channels"), "duration": p["duration"]}
        elif low.endswith((".mp4", ".m4v", ".mov")):
            import mmap as _mm
            with open(full, "rb") as fh, _mm.mmap(fh.fileno(), 0, access=_mm.ACCESS_READ) as d:
                trs = compat.mp4_tracks(d)
            v = next((t for t in trs if t["kind"] == "vide"), {})
            a = next((t for t in trs if t["kind"] == "soun"), {})
            names = {"avc1": "H.264", "avc3": "H.264", "hvc1": "HEVC", "hev1": "HEVC", "mp4a": "AAC", "ac-3": "Dolby Digital (AC3)", "ec-3": "Dolby Digital Plus"}
            dur = max((smp[2] for smp in v.get("samples", [])), default=0) / 1000 + v.get("frame_dur", 0)
            info = {"container": "MP4", "width": v.get("width"), "height": v.get("height"),
                    "fps": round(1 / v["frame_dur"], 2) if v.get("frame_dur") else None,
                    "video": names.get(v.get("fourcc"), v.get("fourcc")), "audio": names.get(a.get("fourcc"), a.get("fourcc")),
                    "channels": a.get("channels"), "duration": round(dur, 1)}
        if info and info.get("duration"):
            info["avgBitrate"] = int(st.st_size * 8 / info["duration"])
    except Exception as e:  # noqa: BLE001
        info = {"error": str(e)}
    _media_info_cache[key] = info
    return info


def resource_title(res):
    """Map a metered resource (media path, music:/live: key) to a human title."""
    if res.startswith(("music:", "live:")):
        return res.split(":", 1)[1]
    if "/hls/" in res:                                   # adaptive ladder segment -> the title of its source video
        key = res.split("/hls/", 1)[1].split("/", 1)[0]
        for t in db.data["titles"]:
            for e in [t] + t.get("episodes", []):
                full = local_media(e.get("video", ""))
                if full and hls.key_for(full) == key:
                    return t["title"] if e is t else f"{t['title']} S{e.get('season', 1)}E{e.get('episode', 1)}"
        return "HLS · " + key
    base = res.replace(".sim.mkv", "")
    for t in db.data["titles"]:
        if t.get("video") and os.path.splitext(t["video"])[0] == os.path.splitext(base)[0]:
            return t["title"]
        for e in t.get("episodes", []):
            if e.get("video") and os.path.splitext(e["video"])[0] == os.path.splitext(base)[0]:
                return f"{t['title']} S{e.get('season', 1)}E{e.get('episode', 1)}"
    for a in db.data["ads"]:
        if a.get("file") == res:
            return "Ad · " + a.get("name", "")
    if "/ads/sprites/" in res:
        return "PIP ad sprites"
    if "/images/" in res:
        return "Artwork"
    return os.path.basename(res)
jobs = compat.CompatJobs(lambda src, out: print(f"[compat] ready: {out}"))


def rel_media(full):
    return "media/" + os.path.relpath(full, MEDIA_DIR).replace(os.sep, "/")


def local_media(rel):
    """Absolute path for a 'media/...' path, or None if it isn't a local media file."""
    if not rel or re.match(r"^https?://", rel):
        return None
    full = os.path.realpath(os.path.join(ROOT, rel))
    return full if full.startswith(os.path.realpath(MEDIA_DIR) + os.sep) and os.path.isfile(full) else None


def compat_check(full, autostart=True):
    """Inspect a local video; start a simulator-copy conversion if its audio is Dolby-only."""
    try:
        info = compat.inspect(full)
    except Exception as e:  # noqa: BLE001
        return {"needed": False, "error": str(e)}
    st = jobs.status(full)
    if info.get("needed") and autostart and st["state"] in ("none", "error"):
        jobs.start(full)
        st = jobs.status(full)
    out = dict(info, state=st["state"])
    if st.get("error"):
        out["error"] = st["error"]
    if st["state"] == "done":
        out["copy"] = rel_media(st["out"])
    return out


# --------------------------------------------------------------------------- utils
def slugify(text):
    s = re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")
    return s or uuid.uuid4().hex[:8]


def abs_url(base, path):
    """Turn a stored media path ('media/videos/x.mp4' or full URL) into an absolute URL."""
    if not path:
        return ""
    if re.match(r"^https?://", path):
        return path
    return base.rstrip("/") + "/" + path.lstrip("/")


def stream_format(url):
    u = url.lower().split("?")[0]
    if u.endswith(".m3u8"):
        return "hls"
    if u.endswith(".mpd"):
        return "dash"
    if u.endswith(".mkv"):
        return "mkv"
    return "mp4"


def public_title(t, base, full=False):
    """Shape a title for the app (absolute URLs, light list version or full details)."""
    out = {
        "id": t["id"],
        "type": t.get("type", "movie"),
        "title": t.get("title", ""),
        "year": t.get("year", ""),
        "genres": t.get("genres", []),
        "rating": t.get("rating", ""),
        "imdb": t.get("imdb", ""),
        "runtime": t.get("runtime", 0),
        "poster": abs_url(base, t.get("poster", "")),
        "backdrop": abs_url(base, t.get("backdrop", "") or t.get("poster", "")),
        "tags": t.get("tags", []),
        "description": t.get("description", ""),
        "popularity": t.get("popularity", 0),
        "added": t.get("added", 0),
    }
    if full:
        out.update({
            "subtitles": [tr.get("label") or tr.get("language", "") for tr in t.get("subtitles", []) if tr.get("file") or tr.get("url")],
            "director": t.get("director", ""),
            "cast": t.get("cast", []),
            "language": t.get("language", ""),
            "resolution": t.get("resolution", ""),
            "episodes": [
                dict({k: e.get(k) for k in ("id", "title", "season", "episode", "runtime", "description")},
                     hasSubtitles=bool([x for x in e.get("subtitles", []) if x.get("file") or x.get("url")]))
                for e in t.get("episodes", [])
            ],
        })
    return out


def resolve_ad_config(title):
    s = db.data["settings"]
    cfg = {
        "enabled": bool(s.get("adsEnabled", True)),
        "preroll": bool(s.get("prerollEnabled", True)),
        "midroll": bool(s.get("midrollEnabled", True)),
        "midrollOffsets": [],
        "midrollInterval": int(s.get("midrollInterval", 600)),
        "podSize": int(s.get("podSize", 1)),
        "prerollPodSize": int(s.get("prerollPodSize", s.get("podSize", 1))),
    }
    ov = (title or {}).get("ads") or {}
    mode = ov.get("mode", "inherit")
    if mode == "off":
        cfg["enabled"] = False
    elif mode == "custom":
        cfg["preroll"] = bool(ov.get("preroll", cfg["preroll"]))
        offs = ov.get("midrolls", [])
        if isinstance(offs, str):
            offs = [o for o in re.split(r"[,\s]+", offs) if o]
        cfg["midrollOffsets"] = sorted({parse_time(o) for o in offs if parse_time(o) > 0})
        cfg["midroll"] = len(cfg["midrollOffsets"]) > 0 or bool(ov.get("midrollInterval"))
        if ov.get("midrollInterval"):
            cfg["midrollInterval"] = int(ov["midrollInterval"])
        if ov.get("podSize"):
            cfg["podSize"] = int(ov["podSize"])
            cfg["prerollPodSize"] = int(ov["podSize"])
    return cfg


def parse_time(v):
    """Accept 90, '90', '1:30', '01:02:03' -> seconds."""
    try:
        if isinstance(v, (int, float)):
            return int(v)
        parts = [int(p) for p in str(v).strip().split(":")]
        secs = 0
        for p in parts:
            secs = secs * 60 + p
        return secs
    except (ValueError, TypeError):
        return 0


def ad_pool():
    return [a for a in db.data["ads"] if a.get("enabled", True) and (a.get("file") or a.get("url"))]


def ad_context(title=None, viewer=""):
    """What the smart picker knows about a break: the title's genres and rating plus the viewer."""
    v = viewers.get(viewer) if viewer and viewers else None
    return {"genres": list((title or {}).get("genres") or []), "rating": (title or {}).get("rating") or "",
            "viewer": viewer or "", "parental": ((v or {}).get("parental") or {}).get("maxRating") or ""}


def ad_len(a):
    return float(a.get("duration", 10) or 10)


def pick_ads(n, exclude=None, ctx=None, max_len=None):
    """Ad decisioning: choose n ads from the enabled pool according to the rotation strategy.
    max_len (seconds): only ads that can play to the end in the time available (PIP over a title)."""
    pool = ad_pool()
    if max_len is not None:
        pool = [a for a in pool if ad_len(a) <= max_len]
    if not pool or n <= 0:
        return []
    strategy = db.data["settings"].get("rotation", "round-robin")
    if strategy == "smart":
        with db.lock:
            return adrank.pick(pool, n, ctx or {}, db.data["stats"], exclude or ())
    chosen = []
    with db.lock:
        for _ in range(n):
            candidates = [a for a in pool if a["id"] not in (exclude or set()) and a not in chosen] or pool
            if strategy == "random":
                a = random.choice(candidates)
            elif strategy == "weighted":
                weights = [max(1, int(c.get("weight", 1))) for c in candidates]
                a = random.choices(candidates, weights=weights, k=1)[0]
            else:  # round-robin
                a = candidates[db._rr % len(candidates)]
                db._rr += 1
            chosen.append(a)
    return chosen


# ---------------------------------------------------------------- PIP ad sprites
SPRITE_TOOL = os.path.join(os.path.dirname(ROOT), "tools", "build", "ad_sprites")
_sprite_lock = threading.Lock()
_sprite_busy = set()
_sprite_slots = threading.Semaphore(3)
_sprite_build = threading.Lock()


class CIDict(dict):
    """JSON object whose keys are matched case-insensitively. Real Roku players lower-case the keys of
    BrightScript objects in FormatJson ("titleId" arrives as "titleid"; the simulator keeps the case), so
    every request body is read through this. Keys keep the spelling they were sent with."""

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self._low = {k.lower(): k for k in self if isinstance(k, str)}

    def _key(self, k):
        if isinstance(k, str) and not super().__contains__(k):
            return self._low.get(k.lower(), k)
        return k

    def __getitem__(self, k):
        return super().__getitem__(self._key(k))

    def __contains__(self, k):
        return super().__contains__(self._key(k))

    def get(self, k, default=None):
        return super().get(self._key(k), default)

    def __setitem__(self, k, v):
        super().__setitem__(k, v)
        if isinstance(k, str):
            self._low[k.lower()] = k

    def pop(self, k, *default):
        return super().pop(self._key(k), *default)


# PIP flip-book: 6x6 frames of 320x180 per 1920x1080 sheet = 36 frames, 3.6 s at 10 fps. A Roku Premiere
# decodes roughly 1.5 megapixels of JPEG a second; 24 fps at 256x144 still froze briefly on the TV, so this
# trades frame rate for a sheet that covers over twice its decode time. SPRITE_BLUR softens each frame
# (Gaussian sigma in frame pixels) so the upscaled window looks soft rather than blocky.
SPRITE_W, SPRITE_FPS, SPRITE_BLUR = 320, 10, 0.3


def sprite_dir(ad_id):
    return os.path.join(MEDIA_DIR, "ads", "sprites", re.sub(r"[^A-Za-z0-9_-]", "_", ad_id))


def sprite_meta(ad_id):
    p = os.path.join(sprite_dir(ad_id), "sprites.json")
    if os.path.exists(p):
        try:
            with open(p, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError):
            return None
    return None


def _sprites_current(meta):
    return bool(meta) and meta.get("frameWidth") == SPRITE_W and float(meta.get("fps") or 0) == SPRITE_FPS \
        and float(meta.get("blur") or 0) == SPRITE_BLUR


def ensure_sprites(ad, wait=False):
    """Make the PIP flip-book sheets for an ad (tools/ad_sprites, AVFoundation)."""
    src = ad.get("file")
    if not src or re.match(r"^https?://", src) or _sprites_current(sprite_meta(ad["id"])):
        return
    full = os.path.join(ROOT, src)
    if not os.path.isfile(full):
        return

    def run():
        try:
            with _sprite_slots:                 # a few at a time: each one decodes a whole video
                _make()
        finally:
            with _sprite_lock:
                _sprite_busy.discard(ad["id"])

    def _make():
        try:
            tool_src = os.path.join(os.path.dirname(ROOT), "tools", "ad_sprites.swift")
            with _sprite_build:
                if not os.path.exists(SPRITE_TOOL) or os.path.getmtime(SPRITE_TOOL) < os.path.getmtime(tool_src):
                    os.makedirs(os.path.dirname(SPRITE_TOOL), exist_ok=True)
                    subprocess.run(["swiftc", "-O", tool_src, "-o", SPRITE_TOOL], check=True, capture_output=True, timeout=600)
            out = sprite_dir(ad["id"])
            if os.path.isdir(out):
                shutil.rmtree(out)
            r = subprocess.run([SPRITE_TOOL, full, out, str(SPRITE_FPS), str(SPRITE_W), str(SPRITE_BLUR)], capture_output=True, text=True, timeout=600)
            print(f"[pip] {ad['id']}: {(r.stdout or r.stderr).strip() or f'exit code {r.returncode}'}")
        except Exception as e:  # noqa: BLE001
            print(f"[pip] {ad['id']}: sprite generation failed: {e}")

    with _sprite_lock:
        if ad["id"] in _sprite_busy:
            return
        _sprite_busy.add(ad["id"])
    if wait:
        run()
    else:
        threading.Thread(target=run, daemon=True).start()


def ad_payload(a, base):
    meta = sprite_meta(a["id"])
    pip = None
    if meta:
        rel = "media/" + os.path.relpath(sprite_dir(a["id"]), MEDIA_DIR).replace(os.sep, "/")
        # ?v= changes whenever the sheets are regenerated: players cache images by URL, and an old sheet
        # with a different grid would be cut into the wrong frames
        v = int(os.path.getmtime(os.path.join(sprite_dir(a["id"]), "sprites.json")))
        pip = dict(meta, sheets=[f"{base}/{rel}/{n}?v={v}" for n in meta["sheets"]])
    return {
        "id": a["id"],
        "name": a.get("name", ""),
        "url": abs_url(base, a.get("file") or a.get("url")),
        "duration": float(a.get("duration", 10) or 10),
        "advertiser": a.get("advertiser", ""),
        "streamFormat": stream_format(a.get("file") or a.get("url")),
        "skipAfter": int(a.get("skipAfter") or 0),
        "pip": pip,
    }


def build_ad_schedule(title, duration, base, viewer=""):
    cfg = resolve_ad_config(title)
    ctx = ad_context(title, viewer)
    s = db.data["settings"]
    fmt = s.get("adFormat", "break")
    sched = {"enabled": cfg["enabled"], "preroll": [], "midrolls": [],
             "format": fmt, "pipSize": int(s.get("pipSize", 25))}
    if not cfg["enabled"]:
        return sched
    # Picture-in-picture ads play OVER the title, so each one must finish before the title ends and
    # before the next PIP break starts (the app shows its "pre-roll" 4 s in). Full-screen breaks pause
    # the title, so any length fits there.
    # "both": the pre-roll is a full-screen break (nothing to overlay yet) and the mid-rolls alternate,
    # picture-in-picture first, then full-screen. Every break carries its own "format" for the app.
    busy_until = 0.0

    def fit(start, n, exclude=None, pip=False):
        nonlocal busy_until
        pip = pip and duration > 0
        room = duration - 2 - start if pip else None
        pod = []
        for _ in range(n):                     # one at a time, so a PIP pod fits the time left
            mine = {a["id"] for a in pod}
            got = pick_ads(1, exclude=(exclude or set()) | mine, ctx=ctx, max_len=room)
            if not got and exclude:            # every ad already ran in this viewing: allow repeats
                got = pick_ads(1, exclude=mine, ctx=ctx, max_len=room)
            if not got or got[0]["id"] in mine:
                break
            pod += got
            if room is not None:
                room -= ad_len(got[0])
        if pip and pod:
            busy_until = start + sum(ad_len(a) for a in pod) + 2
        return pod

    used = set()
    if cfg["preroll"]:
        sched["preroll"] = [ad_payload(a, base) for a in fit(4, cfg["prerollPodSize"], pip=fmt == "pip")]
        used = {a["id"] for a in sched["preroll"]}
    if cfg["midroll"]:
        offsets = list(cfg["midrollOffsets"])
        if not offsets and cfg["midrollInterval"] > 0 and duration > 0:
            t = cfg["midrollInterval"]
            while t < duration - 15:  # never put a break in the last 15 seconds
                offsets.append(t)
                t += cfg["midrollInterval"]
        n_mid = 0
        for off in offsets:
            if duration and off >= duration:
                continue
            brk = "pip" if fmt == "pip" or (fmt == "both" and n_mid % 2 == 0) else "break"
            if off < busy_until:
                off = int(busy_until + 0.999)   # the previous PIP ad is still on screen: start after it
                if off >= duration - 15:
                    continue
            pod = [ad_payload(a, base) for a in fit(off, cfg["podSize"], exclude=used, pip=brk == "pip")]
            used |= {a["id"] for a in pod}          # no repeats within one viewing while others are left
            if pod:
                sched["midrolls"].append({"offset": off, "ads": pod, "format": brk})
                n_mid += 1
    return sched


def https_get(url, timeout=8, headers=None):
    h = {"User-Agent": UA, "Accept": "application/json, text/plain, */*"}
    h.update(headers or {})
    req = urllib.request.Request(url, headers=h)
    # certificates are always verified (tls.py finds root certificates when this Python ships without them)
    return urllib.request.urlopen(req, timeout=timeout, context=tls.CONTEXT)


# --------------------------------------------------------------------------- subtitles (SRT / WebVTT)
_TS = re.compile(r"(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})|(\d{1,2}):(\d{2})[,.](\d{1,3})")


def _ts(text):
    m = _TS.search(text)
    if not m:
        return None
    if m.group(1) is not None:
        h, mi, se, ms = m.group(1), m.group(2), m.group(3), m.group(4)
    else:
        h, mi, se, ms = "0", m.group(5), m.group(6), m.group(7)
    return int(h) * 3600 + int(mi) * 60 + int(se) + int(ms.ljust(3, "0")) / 1000.0


def decode_subtitle_bytes(raw):
    """Subtitle files arrive in many encodings; normalise to clean UTF-8 text."""
    for enc in ("utf-8-sig", "utf-16"):
        try:
            text = raw.decode(enc)
            if enc == "utf-16" and not raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
                raise UnicodeError
            break
        except UnicodeError:
            continue
    else:
        text = raw.decode("cp1252", "replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def parse_subtitles(text):
    """Parse SRT (or WebVTT) into [{s, e, t}] cues; styling tags are stripped."""
    cues = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [l for l in block.split("\n") if l.strip()]
        for i, line in enumerate(lines):
            if "-->" in line:
                a, b = line.split("-->", 1)
                s, e = _ts(a), _ts(b)
                body = "\n".join(lines[i + 1:])
                body = re.sub(r"<[^>]+>|\{\\[^}]*\}", "", body).strip()
                if s is not None and e is not None and body:
                    cues.append({"s": round(s, 3), "e": round(max(e, s + 0.2), 3), "t": body})
                break
    cues.sort(key=lambda c: c["s"])
    return cues


def subtitle_payload(tracks, base):
    out = []
    for i, tr in enumerate(tracks or []):
        f = tr.get("file") or tr.get("url") or ""
        if not f:
            continue
        out.append({
            "label": tr.get("label") or tr.get("language") or f"Track {i + 1}",
            "language": tr.get("language", ""),
            "url": abs_url(base, f),
            "cuesUrl": f"{base}/api/subtitles?path=" + urllib.parse.quote(f, safe=""),
        })
    return out


# --------------------------------------------------------------------------- Kick resolver
_kick_cache = {}


def kick_lookup(slug):
    """Ask kick.com for a channel's live status + HLS playback URL (cached 45s)."""
    # accept "wappyflanker", "kick.com/wappyflanker" or "https://kick.com/wappyflanker/"
    slug = re.sub(r"^(https?://)?(www\.)?kick\.com/", "", (slug or "").strip()).strip("/").split("/")[0].split("?")[0]
    now = time.time()
    hit = _kick_cache.get(slug)
    if hit and now - hit[0] < 45:
        return hit[1]
    info = {"ok": False, "isLive": False, "playbackUrl": "", "error": ""}
    try:
        with https_get(f"https://kick.com/api/v2/channels/{urllib.parse.quote(slug)}") as r:
            j = json.loads(r.read().decode("utf-8", "replace"))
        ls = j.get("livestream") or {}
        info.update({
            "ok": True,
            "isLive": bool(ls.get("is_live")),
            "playbackUrl": j.get("playback_url") or "",
            "streamTitle": ls.get("session_title", ""),
            "viewers": ls.get("viewer_count", 0),
            "category": ((ls.get("categories") or [{}])[0] or {}).get("name", ""),
            "avatar": ((j.get("user") or {}).get("profile_pic") or ""),
            "thumbnail": ((ls.get("thumbnail") or {}).get("url") or ""),
        })
    except urllib.error.HTTPError as e:
        info["error"] = f"kick.com HTTP {e.code} (Cloudflare may be blocking server requests)"
    except Exception as e:  # noqa: BLE001
        info["error"] = f"kick.com lookup failed: {e}"
    _kick_cache[slug] = (now, info)
    return info


def live_initials(name):
    """Two letters for a streamer's avatar circle: 'Adin Ross' -> AR, 'BigBoss' -> BB, 'bistecone' -> BI."""
    words = [w for w in re.split(r"[\s_.\-]+", (name or "").strip()) if w]
    if len(words) >= 2:
        return (words[0][0] + words[1][0]).upper()
    w = words[0] if words else "?"
    caps = [ch for ch in w[1:] if ch.isupper()]
    return (w[0] + (caps[0] if caps else w[1:2])).upper()


def live_status(ch, base):
    """Return the app-facing description of a live channel incl. a playable URL."""
    out = {
        "id": ch["id"], "name": ch.get("name", ""), "slug": ch.get("slug", ""),
        "source": ch.get("source", "kick"), "delivery": ch.get("delivery", "direct"),
        "description": ch.get("description", ""), "category": ch.get("category", ""),
        "avatar": abs_url(base, ch.get("avatar", "")), "streamTitle": "", "viewers": 0,
        "isLive": False, "url": "", "note": "", "thumbnail": "",
        "initials": live_initials(ch.get("name") or ch.get("slug", "")),
        # generated placeholder avatars (media/images/live-N-avatar.png) are drawn by the app instead
        "avatarCustom": bool(ch.get("avatar")) and not re.search(r"live-\d+-avatar\.png$", ch.get("avatar", "")),
    }
    upstream = ""
    if ch.get("source") == "kick" and ch.get("slug"):
        k = kick_lookup(ch["slug"])
        if k["ok"]:
            out.update({"isLive": k["isLive"], "streamTitle": k.get("streamTitle", ""),
                        "viewers": k.get("viewers", 0), "category": k.get("category") or out["category"]})
            if k["isLive"] and k.get("thumbnail"):
                out["thumbnail"] = k["thumbnail"]          # Kick's live frame grab, used by the Live card preview
            if k.get("avatar") and ch.get("useKickAvatar", False):
                out["avatar"] = k["avatar"]
                out["avatarCustom"] = True
            upstream = k["playbackUrl"] if k["isLive"] else ""
            if not k["isLive"]:
                out["note"] = "Channel is offline on Kick"
        else:
            out["note"] = k["error"]
    elif ch.get("source") == "hls":
        upstream = ch.get("hlsUrl", "")
        out["isLive"] = bool(upstream)
    if not upstream and ch.get("fallbackHlsUrl"):
        upstream = ch["fallbackHlsUrl"]
        out["note"] = (out["note"] + " — playing fallback HLS").strip(" —")
        out["isLive"] = True
        out["fallback"] = True
    if upstream:
        out["upstream"] = upstream
        out["url"] = (f"{base}/live/{ch['id']}/index.m3u8" if ch.get("delivery") == "proxy" else upstream)
    return out


NEW_DAYS = 14      # a title counts as new for this long after it was added (or while tagged "new")


def is_new(t):
    """New Arrivals: tagged "new" by hand, or added in the last NEW_DAYS days."""
    return "new" in (t.get("tags") or []) or time.time() - int(t.get("added") or 0) < NEW_DAYS * 86400


def ads_allowed(lic):
    """May an ad run next to a programme with this licence? Public domain or a Creative Commons licence
    without NonCommercial. Retro TV only ever picks such programmes; Nexus TV also carries NC shows,
    which stay ad-free."""
    lic = (lic or "").lower()
    return ("publicdomain" in lic or "creativecommons" in lic) and "-nc" not in lic


_now_playing = {}


def icy_now_playing(stream_url):
    """(title, artist) from the Icecast/Shoutcast "StreamTitle='Artist - Title'" metadata inside the stream:
    reads up to one metadata block (a few KB of audio) and hangs up."""
    with https_get(stream_url, timeout=8, headers={"Icy-MetaData": "1", "Accept": "*/*"}) as r:
        every = int(r.headers.get("icy-metaint") or 0)
        if not every or every > 256 * 1024:
            return "", ""
        r.read(every)
        size = (r.read(1) or b"\0")[0] * 16
        meta = r.read(size).rstrip(b"\0").decode("utf-8", "replace")
    m = re.search(r"StreamTitle='(.*?)';", meta)
    text = html.unescape(m.group(1)).strip() if m else ""
    if " - " in text:
        artist, title = text.split(" - ", 1)
        return title.strip()[:120], artist.strip()[:80]
    return text[:120], ""


def radio_now_playing(ch):
    """(title, composer/artist) for a live station from its optional nowPlayingUrl, cached 20 s.
    Understands the {"nowPlaying": {"record": {...}}} shape (Amperwave/Zoomer stations) and plain
    {"title", "artist"} JSON; anything else falls back to the station's tagline."""
    url = ch.get("nowPlayingUrl") or ""
    if not url:
        return "", ""
    if url == "icy":                                     # the song title the stream itself carries
        url = "icy:" + ch["streamUrl"]
    hit = _now_playing.get(url)
    if hit and time.time() - hit[0] < 20:
        return hit[1]
    out = ("", "")
    try:
        if url.startswith("icy:"):
            out = icy_now_playing(url[4:])
            _now_playing[url] = (time.time(), out)
            return out
        with https_get(url, timeout=6, headers={"Accept": "application/json"}) as r:
            j = json.loads(r.read().decode("utf-8", "replace"))
        rec = ((j.get("nowPlaying") or {}).get("record")) or j
        title = html.unescape(str(rec.get("title") or "")).strip()
        who = html.unescape(str(rec.get("composer") or rec.get("artist") or "")).strip()
        who = re.sub(r"\s*\(\d{3,4}\s*-\s*\d{3,4}\)\s*[A-Z/]{0,8}$", "", who)        # "Igor Stravinsky (1882-1971) RUS" -> name
        if title.isupper():
            title = title.title()
        if who.isupper():
            who = who.title()
        out = (title[:120], who[:80])
    except Exception as e:  # noqa: BLE001
        print(f"[radio] now playing for {ch['id']}: {e}")
    _now_playing[url] = (time.time(), out)
    return out


def fast_admin(eng, key):
    """Channels and line-up status for the admin's Retro TV / Nexus TV tabs, with how many programmes in
    each pool may carry ads."""
    status = {}
    for c in db.data[key]["channels"]:
        st = dict(eng.status(c["id"]))
        progs = (eng.pools.get(c["id"]) or {}).get("programs") or []
        st["adOk"] = sum(1 for p in progs if ads_allowed(p.get("license")))
        status[c["id"]] = st
    return {"channels": db.data[key]["channels"], "status": status}


def renumber_radio():
    """Radio channel numbers follow the preset keys: the live stations that are on take 1..L in their list order,
    the archive stations that are on follow from L+1 (in their current order), and stations that are off are
    numbered after those so they keep their place if switched back on. Call with db.lock held."""
    live = db.data.setdefault("radioLive", {"stations": []})["stations"]
    arch = sorted(db.data.get("radio", {}).get("channels", []), key=lambda c: c.get("number", 99))
    db.data["radio"]["channels"] = arch
    on = lambda c: c.get("enabled", True) is not False
    order = [c for c in live if on(c) and c.get("streamUrl")] + [c for c in arch if on(c)]
    order += [c for c in live if c not in order] + [c for c in arch if c not in order]
    changed = False
    for n, c in enumerate(order, 1):
        if c.get("number") != n:
            c["number"], changed = n, True
    return changed


def retro_guide(hours, which="retro"):
    """Upcoming programmes per channel of Retro TV or Nexus TV, for the MCP agent (get_retro_guide / publish_retro_picks)."""
    eng = {"nexustv": nexustv, "trailers": trl}.get(which, tv)
    now = time.time()
    out = []
    for c in eng.channels():
        progs = [{"title": p["title"], "show": p.get("show", ""), "start": p["start"], "end": p["end"],
                  "local": time.strftime("%a %H:%M", time.localtime(p["start"])), "minutes": round((p["end"] - p["start"]) / 60)}
                 for p in eng.programmes_between(c["id"], now, now + hours * 3600) if p["end"] > now]
        out.append({"channel": c["id"], "number": c.get("number"), "name": c["name"], "programmes": progs})
    return out


def retro_pick(cid, prog, eng=None):
    """The agent's pick for a channel if it is this programme (matched by start time).
    Retro TV and Nexus TV keep separate picks (mcp_recs.PICK_KEYS)."""
    key = mcp_recs.PICK_KEYS["nexustv"] if eng is not None and eng is nexustv else \
        mcp_recs.PICK_KEYS["trailers"] if eng is not None and eng is trl else mcp_recs.PICK_KEYS["retro"]
    p = ((viewers.shared(key) or {}).get("picks") or {}).get(cid)
    if p and prog and p["start"] == prog.get("start"):
        return p
    return None


# --------------------------------------------------------------------------- HTTP handler
class Handler(BaseHTTPRequestHandler):
    server_version = "NexusCDN/1.0"
    protocol_version = "HTTP/1.1"

    # ---- plumbing
    def log_message(self, fmt, *args):
        if "--verbose" in sys.argv or not self.path.startswith(("/media/", "/api/telemetry", "/api/admin/live-stats", "/api/track",
                                                                                   "/api/device/heartbeat", "/api/admin/device-perf", "/api/stats/client")):
            print("[%s] %s %s" % (time.strftime("%H:%M:%S"), self.address_string(), fmt % args))

    @property
    def base(self):
        host = self.headers.get("Host") or f"{self.server.server_address[0]}:{self.server.server_address[1]}"
        return f"http://{host}"

    def cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS, HEAD")
        self.send_header("Access-Control-Allow-Headers", "*")
        self.send_header("Access-Control-Expose-Headers", "Content-Length, Content-Range, Accept-Ranges")

    def send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_text(self, text, ctype="text/plain; charset=utf-8", status=200):
        body = text.encode("utf-8")
        self.send_response(status)
        self.cors()
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def error(self, status, msg):
        self.send_json({"error": msg}, status)

    def read_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b"{}"
        try:
            return json.loads(raw.decode("utf-8") or "{}", object_hook=CIDict)
        except json.JSONDecodeError:
            return None

    def do_OPTIONS(self):
        self.send_response(204)
        self.cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    # ---- routing
    def route(self):
        u = urllib.parse.urlparse(self.path)
        return u.path.rstrip("/") or "/", urllib.parse.parse_qs(u.query)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        path, q = self.route()
        try:
            if path == "/":
                return self.redirect("/admin")
            if path in ("/admin", "/admin/index.html"):
                return self.serve_file(os.path.join(ADMIN_DIR, "index.html"))
            if path.startswith("/media/"):
                return self.serve_media(path[len("/media/"):])
            if path == "/api/health":
                return self.send_json({"ok": True, "name": "NEXUS CDN", "time": int(time.time())})
            if path == "/api/home":
                return self.api_home(q)
            if path == "/mcp":
                return self.send_json({"error": "This MCP endpoint uses POST (Streamable HTTP, JSON responses)."}, 405)
            if path == "/api/admin/agents/connect":
                return self.send_json(self.agent_connect_status())
            if path == "/api/admin/agents":
                return self.api_agents()
            if path == "/api/catalog":
                return self.api_catalog(q)
            if path == "/api/viewer/state":
                return self.api_viewer_state(q)
            m = re.match(r"^/api/titles/([^/]+)$", path)
            if m:
                t = db.title(m.group(1))
                if t and not mcp_recs.allowed_for(t, self.viewer_q(q)[1]):
                    return self.error(403, "Blocked by parental controls")
                return self.send_json(public_title(t, self.base, full=True)) if t else self.error(404, "not found")
            m = re.match(r"^/api/playback/([^/]+)$", path)
            if m:
                return self.api_playback(m.group(1), q)
            if path == "/api/stats/client":
                me = self.client_address[0]
                streams = [dict(x, title=resource_title(x["resource"])) for x in meter.active(me, idle=60) if x["kind"] != "image"]
                return self.send_json({"client": me, "now": int(time.time()), "streams": streams, "perf": devperf.latest(me)})
            if path == "/api/admin/device-perf":
                return self.send_json({"devices": devperf.snapshot()})
            if path == "/api/admin/live-stats":
                snap = meter.snapshot()
                act = [dict(x, title=resource_title(x["resource"])) for x in meter.active() if x["kind"] != "image"]
                per_title = collections.Counter()
                for res, b in snap.pop("topResources"):
                    if "/images/" not in res:                  # artwork isn't streaming traffic
                        per_title[resource_title(res)] += b
                rates = collections.Counter()
                for a in act:
                    rates[a["client"]] += a["bps"]
                snap.update({"active": act, "clients": len({a["client"] for a in act}),
                             "perTitle": per_title.most_common(10), "devices": netmon.snapshot(rates, meter.active(idle=60)),
                             "lab": dict(shaper.config(), switches=netmon.switch_log()[:10])})
                return self.send_json(snap)
            if path == "/api/music":
                return self.send_json(music.shows(self.base))
            if path == "/api/music/spectrum":
                u = (q.get("u") or [""])[0]
                if not music.allowed(u):
                    return self.error(404, "unknown track")
                return self.send_json(music.spectrum(u))
            if path == "/api/music/stream" or path.startswith("/api/music/stream/"):   # file name in the path = format hint
                return self.music_stream((q.get("u") or [""])[0])
            if path == "/api/fast":
                return self.api_fast_channels()
            if path == "/api/fast/epg":
                return self.api_fast_epg(q)
            m = re.match(r"^/api/fast/tune/([^/]+)$", path)
            if m:
                return self.api_fast_tune(m.group(1), q)
            if path == "/api/radio/epg":
                return self.api_fast_epg(q, radio)
            m = re.match(r"^/api/radio/tune/([^/]+)$", path)
            if m:
                return self.api_fast_tune(m.group(1), q, radio)
            m = re.match(r"^/api/radio/live/([^/]+)/piece\.mp3$", path)
            if m:
                return self.radio_live_piece(m.group(1))
            if path == "/api/admin/radio/live":
                return self.send_json({"stations": db.data.setdefault("radioLive", {"stations": []})["stations"]})
            if path.startswith("/api/radio/stream"):                 # file name in the path = format hint
                return self.radio_stream((q.get("u") or [""])[0], float((q.get("f") or ["0"])[0] or 0))
            if path == "/api/admin/radio":
                return self.send_json(fast_admin(radio, "radio"))
            if path == "/api/trailers/rows":
                return self.api_trailer_rows(q)
            m = re.match(r"^/trl/thumb/([A-Za-z0-9._-]{1,120})\.jpg$", path)
            if m:
                return self.api_trailer_thumb(m.group(1))
            if path == "/api/trailers/epg":
                return self.api_fast_epg(q, trl)
            m = re.match(r"^/api/trailers/tune/([^/]+)$", path)
            if m:
                return self.api_fast_tune(m.group(1), q, trl)
            if path == "/api/admin/trailers":
                return self.send_json(dict(fast_admin(trl, "trailers"), summary=trl.summary(),
                                           stats=db.data.get("trailerStats") or {}))
            if path == "/api/nexustv/epg":
                return self.api_fast_epg(q, nexustv)
            m = re.match(r"^/api/nexustv/tune/([^/]+)$", path)
            if m:
                return self.api_fast_tune(m.group(1), q, nexustv)
            if path == "/api/admin/nexustv":
                return self.send_json(fast_admin(nexustv, "nexustv"))
            if path == "/api/admin/fast":
                return self.send_json(fast_admin(tv, "fast"))
            if path == "/api/youtube":
                return self.send_json({"items": youtube.public(db.data["youtube"], self.base, https_get)})
            if path == "/api/admin/youtube":
                return self.send_json({"items": db.data["youtube"]})
            if path == "/api/actors":
                return self.send_json({"actors": [{k: a[k] for k in ("name", "catalogCount", "catalogTitles")}
                                                  for a in directors.catalog_actors(db.data["titles"])]})
            if path == "/api/actors/filmography":
                name = (q.get("name") or [""])[0].strip()
                actors = directors.catalog_actors(db.data["titles"])
                if name not in [a["name"] for a in actors]:
                    return self.error(404, "not a catalogue actor")
                directors.set_hints(actors)
                return self.send_json(directors.public(directors.get(name, https_get, directors.ACTOR),
                                                       db.data["titles"], self.base))
            if path == "/api/directors":
                return self.send_json({"directors": directors.catalog_directors(db.data["titles"])})
            if path == "/api/directors/filmography":
                name = (q.get("name") or [""])[0].strip()
                if name not in [d["name"] for d in directors.catalog_directors(db.data["titles"])]:
                    return self.error(404, "not a catalogue director")
                return self.send_json(directors.public(directors.get(name, https_get), db.data["titles"], self.base))
            m = re.match(r"^/dir/poster/(Q\d{1,12})\.img$", path)
            if m:
                try:
                    data, ctype = directors.poster(m.group(1), https_get)
                except directors.RateLimited:
                    data, ctype = None, None
                except Exception as e:  # noqa: BLE001
                    print(f"  [directors] cover {m.group(1)} failed: {e!r}", flush=True)
                    data, ctype = None, None
                if not data:
                    return self.error(404, "no poster")
                self.send_response(200)
                self.cors()
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "max-age=86400")
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(data)
                return
            m = re.match(r"^/trick/([A-Za-z0-9_.-]+)/(\d{1,5})\.jpg$", path)
            if m:
                fp = trickplay.frame_path(m.group(1), m.group(2))
                if not fp:
                    return self.error(404, "no frame")
                with open(fp, "rb") as f:
                    data = f.read()
                self.send_response(200)
                self.cors()
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "max-age=86400")
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(data)
                return
            m = re.match(r"^/yt/thumb/([A-Za-z0-9_-]{11})\.jpg$", path)
            if m:
                data = youtube.thumbnail(m.group(1), https_get)
                if not data:
                    return self.error(404, "no thumbnail")
                self.send_response(200)
                self.cors()
                self.send_header("Content-Type", "image/jpeg")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "max-age=600")
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(data)
                return
            if path == "/api/live":
                return self.send_json({"channels": [live_status(c, self.base) for c in db.data["live"]]})
            m = re.match(r"^/api/live/chat/([^/]+)$", path)
            if m:
                return self.api_live_chat(m.group(1), q)
            m = re.match(r"^/api/live/([^/]+)$", path)
            if m:
                ch = db.live(m.group(1))
                return self.send_json(live_status(ch, self.base)) if ch else self.error(404, "not found")
            m = re.match(r"^/live/([^/]+)/index\.m3u8$", path)
            if m:
                return self.live_proxy_entry(m.group(1))
            if path == "/hlsproxy":
                return self.hls_proxy((q.get("u") or [""])[0])
            m = re.match(r"^/vast/([^/]+)\.xml$", path)
            if m:
                return self.vast(m.group(1), (q.get("viewer") or [""])[0][:64])
            m = re.match(r"^/vmap/([^/]+)\.xml$", path)
            if m:
                return self.vmap(m.group(1), (q.get("viewer") or [""])[0][:64])
            if path == "/api/track":                      # VAST tracking pixels
                return self.api_track(q)
            if path == "/api/admin/ads/explain":
                return self.api_ad_explain(q)
            if path == "/api/subtitles":
                return self.api_subtitles((q.get("path") or [""])[0])
            if path == "/api/genres":
                return self.send_json({"genres": self.genres()})
            # ---- admin reads
            if path == "/api/admin/db":
                out = dict(db.data)
                if "kickApp" in out:                      # never hand the Kick client secret to a browser
                    out["kickApp"] = kick.public_cfg()
                return self.send_json(out)
            if path == "/api/admin/kick":
                return self.send_json(kick.status())
            if path == "/api/admin/shaper":
                return self.send_json(shaper.config())
            if path == "/api/admin/imdb":
                return self.send_json(imdb_ratings.status())
            if path == "/api/admin/hls":
                return self.send_json(dict(hls.overview(), titles=self.hls_titles()))
            if path == "/api/admin/files":
                return self.api_files()
            if path == "/api/admin/compat":
                full = local_media((q.get("path") or [""])[0])
                if not full:
                    return self.error(404, "file not found")
                return self.send_json(compat_check(full, autostart=False))
            if path == "/api/admin/probe":
                return self.api_probe((q.get("path") or [""])[0])
            return self.error(404, "no route")
        except BrokenPipeError:
            pass
        except ConnectionResetError:
            pass

    def do_POST(self):
        path, q = self.route()
        if path == "/mcp":
            return self.api_mcp()
        if path == "/api/watch":
            return self.api_watch()
        if path == "/api/telemetry":
            body = self.read_json() or {}
            netmon.record(self.client_address[0], body)
            devperf.heartbeat(self.client_address[0], {"viewer": body.get("viewer"), "screen": "Player"})
            return self.send_json({"ok": True})
        if path == "/api/device/heartbeat":
            devperf.heartbeat(self.client_address[0], self.read_json() or {})
            return self.send_json({"ok": True})
        if path == "/api/handoff":
            return self.api_handoff()
        if path == "/api/trailers/want":
            return self.api_trailer_want()
        if path in ("/api/trailers/open", "/api/trailers/watched"):
            return self.api_trailer_event(path.endswith("/open"))
        if path == "/api/youtube/launch":
            return self.api_youtube_launch()
        if path in ("/api/viewer/list", "/api/viewer/rate", "/api/viewer/parental", "/api/viewer/pin"):
            return self.api_viewer_write(path.rsplit("/", 1)[1])
        if path == "/api/admin/viewers/merge":
            body = self.read_json() or {}
            into, srcs = str(body.get("into") or ""), [str(x) for x in (body.get("from") or [])]
            if viewers.get(into) is None:
                return self.error(404, "unknown viewer to merge into")
            done = [x for x in srcs if viewers.merge(x, into)]
            print(f"[viewers] merged {', '.join(done) or 'nothing'} into {into}", flush=True)
            return self.send_json({"ok": True, "merged": done, "into": into})
        if path == "/api/admin/viewers/delete":
            vid = (q.get("viewer") or [""])[0]
            if not viewers.delete(vid):
                return self.error(404, "unknown viewer")
            print(f"[viewers] deleted {vid}", flush=True)
            return self.send_json({"ok": True})
        if path == "/api/admin/viewers/parental":                # change the rating limit, keep the PIN
            vid = (q.get("viewer") or [""])[0]
            mr = (q.get("maxRating") or [""])[0]
            if viewers.get(vid) is None:
                return self.error(404, "unknown viewer")
            if mr and mr not in mcp_recs.RATING_LEVELS:
                return self.error(400, "maxRating must be one of " + ", ".join(mcp_recs.RATING_LEVELS))
            viewers.set_parental(vid, max_rating=mr)
            print(f"[viewers] {vid} parental limit -> {mr or 'none'}", flush=True)
            return self.send_json({"ok": True, "parental": viewers.parental(vid)})
        if path == "/api/admin/viewers/reset-parental":
            vid = (q.get("viewer") or [""])[0]
            if viewers.get(vid) is None:
                return self.error(404, "unknown viewer")
            viewers.reset_parental(vid)
            return self.send_json({"ok": True})
        if path == "/api/admin/kick/test":
            return self.send_json(kick.test())
        if path == "/api/admin/agents/connect":
            return self.api_agent_connect()
        if path == "/api/admin/agents/clear":
            vid = (q.get("viewer") or [""])[0]
            if viewers.get(vid) is None:
                return self.error(404, "unknown viewer")
            viewers.set_recs(vid, None)
            return self.send_json({"ok": True})
        if path == "/api/admin/compat":
            full = local_media((q.get("path") or [""])[0])
            if not full:
                return self.error(404, "file not found")
            if (q.get("force") or ["0"])[0] == "1":
                jobs.start(full)
            return self.send_json(compat_check(full))
        if path == "/api/admin/compat/scan":
            report = []
            for t in db.data["titles"]:
                srcs = [(t["title"], t.get("video"))] + [(f"{t['title']} S{e.get('season', 1)}E{e.get('episode', 1)}", e.get("video"))
                                                         for e in t.get("episodes", [])]
                for label, rel in srcs:
                    full = local_media(rel)
                    if full:
                        c = compat_check(full)
                        if c.get("needed") or c.get("state") not in ("none",):
                            report.append({"title": label, "path": rel, "state": c.get("state"), "needed": c.get("needed"),
                                           "audio": c.get("audio"), "error": c.get("error", "")})
            return self.send_json({"items": report})
        if path == "/api/admin/music/refresh":
            threading.Thread(target=music.build, kwargs={"force": True}, daemon=True).start()
            return self.send_json({"ok": True})
        if path in ("/api/admin/fast/refresh", "/api/admin/nexustv/refresh", "/api/admin/radio/refresh",
                    "/api/admin/trailers/refresh"):
            cid = (q.get("id") or [""])[0] or None
            {"fast": tv, "nexustv": nexustv, "radio": radio, "trailers": trl}[path.split("/")[3]].refresh(cid)
            return self.send_json({"ok": True, "refreshing": cid or "all"})
        if path == "/api/track":
            return self.api_track(q)
        if path == "/api/admin/mirror":
            return self.api_mirror()
        return self.admin_write("POST", path, q)

    def do_PUT(self):
        path, q = self.route()
        if path == "/api/admin/upload":
            return self.api_upload(q)
        return self.admin_write("PUT", path, q)

    def do_DELETE(self):
        path, q = self.route()
        if path == "/mcp":                       # session termination: sessions are stateless here
            return self.send_json({"ok": True})
        return self.admin_write("DELETE", path, q)

    def redirect(self, loc, status=302):
        self.send_response(status)
        self.cors()
        self.send_header("Location", loc)
        self.send_header("Content-Length", "0")
        self.end_headers()

    # ---- static files with Range support
    def serve_media(self, rel):
        rel = urllib.parse.unquote(rel)
        full = os.path.realpath(os.path.join(MEDIA_DIR, rel))
        if not full.startswith(os.path.realpath(MEDIA_DIR) + os.sep):
            return self.error(403, "forbidden")
        return self.serve_file(full, cache=True, resource="media/" + rel)

    def serve_file(self, full, cache=False, resource=None):
        if not os.path.isfile(full):
            return self.error(404, "file not found")
        if resource and "/images/" not in resource:
            shaper.delay(self.client_address[0])      # Network lab: extra latency
        size = os.path.getsize(full)
        ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
        start, end = 0, size - 1
        rng = self.headers.get("Range")
        status = 200
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng)
            if m:
                if m.group(1):
                    start = int(m.group(1))
                    if m.group(2):
                        end = min(int(m.group(2)), size - 1)
                elif m.group(2):  # suffix range: last N bytes
                    start = max(0, size - int(m.group(2)))
                if start >= size:
                    self.send_response(416)
                    self.cors()
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status = 206
        length = end - start + 1
        self.send_response(status)
        self.cors()
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(length))
        # HLS ladders: never cached by the player, so every segment really crosses the network
        # (the Wi-Fi monitor sees each level fetched, and Network lab limits apply on replays too)
        no_cache = not cache or (resource is not None and "/hls/" in resource)
        self.send_header("Cache-Control", "no-store" if no_cache else "public, max-age=3600")
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command == "HEAD":
            return
        # Network lab (shaper.py): per-TV bandwidth limit for media, artwork excluded
        ip = self.client_address[0]
        shaped = bool(resource) and "/images/" not in resource and shaper.limit_for(ip) > 0
        piece = shaper.piece_size(ip, CHUNK) if shaped else CHUNK
        lvl = re.search(r"/hls/[^/]+/(\d+)p/seg(\d+)\.m4s$", resource or "")
        if lvl and self.command != "HEAD":
            netmon.cdn_fetch(ip, int(lvl.group(1)), int(lvl.group(2)))   # which level this TV is downloading now
        with open(full, "rb") as f:
            f.seek(start)
            remaining = length
            while remaining > 0:
                buf = f.read(min(piece, remaining))
                if not buf:
                    break
                if shaped:
                    shaper.consume(ip, len(buf))
                self.wfile.write(buf)
                remaining -= len(buf)
                if resource:
                    kind = "ad" if "/ads/" in resource else "image" if "/images/" in resource else "video"
                    meter.add(self.client_address[0], resource, kind, len(buf), pos=end + 1 - remaining, size=size)

    # ---- public API
    def all_public(self):
        return [public_title(t, self.base) for t in db.data["titles"] if t.get("published", True)]

    def genres(self):
        g = set()
        for t in db.data["titles"]:
            g.update(t.get("genres", []))
        base = db.data["settings"].get("genres") or []
        return sorted(set(base) | g)

    def viewer_q(self, q):
        """(viewer id, parental settings) from ?viewer= — parental is None when no limit applies."""
        vid = ((q or {}).get("viewer") or [""])[0][:64]
        v = viewers.get(vid) if vid else None
        return vid, (v or {}).get("parental")

    def api_home(self, q=None):
        vid, parental = self.viewer_q(q)
        items = [t for t in self.all_public() if mcp_recs.allowed_for(t, parental)]
        by_pop = sorted(items, key=lambda t: -float(t.get("popularity") or 0))
        rows = [
            {"id": "popular", "title": "Popular", "items": [t for t in by_pop if t["type"] != "live"][:20]},
            {"id": "movies", "title": "Movies", "items": [t for t in by_pop if t["type"] == "movie"][:20]},
            {"id": "series", "title": "Popular Series", "items": [t for t in by_pop if t["type"] == "series"][:20]},
            {"id": "featured", "title": "Featured Movies",
             "items": [t for t in by_pop if t["type"] == "movie" and "featured" in t["tags"]][:20]},
            {"id": "new", "title": "New Arrivals",
             "items": sorted([t for t in items if is_new(t)], key=lambda t: -int(t.get("added") or 0))[:20]},
        ]
        hero = next((t for t in by_pop if "featured" in t["tags"]), by_pop[0] if by_pop else None)
        kicker = "FEATURED"
        vid = ((q or {}).get("viewer") or [""])[0]
        by_id = {t["id"]: t for t in items}
        ann = viewers.shared("announcement") or {}
        news = [dict(by_id[r["id"]], reason=r["reason"]) for r in ann.get("items", [])
                if r["id"] in by_id] if ann.get("expires", 0) > time.time() else []
        if news:
            rows.insert(0, {"id": "announcement", "title": ann.get("headline") or "New on NEXUS", "items": news,
                            "agent": True, "published": ann.get("published", 0)})
            hero, kicker = news[0], "JUST ADDED"
        if vid:
            viewers.touch(vid, ((q or {}).get("name") or [""])[0])
            v = viewers.get(vid) or {}
            recs = v.get("recs") or {}
            picks = [dict(by_id[r["id"]], reason=r["reason"]) for r in recs.get("items", []) if r["id"] in by_id]
            mine = [by_id[i] for i in v.get("myList", []) if i in by_id]
            if mine:
                rows.insert(0, {"id": "mylist", "title": "My List", "items": mine})
            if picks:
                head, _ = mcp_recs.fit_headline(recs.get("headline") or "Recommended for you", recs.get("items", []),
                                                {t["id"]: t for t in db.data["titles"]})
                rows.insert(0, {"id": "recommended", "title": head,
                                "items": picks, "agent": True, "published": recs.get("published", 0)})
                hero, kicker = picks[0], "PICKED FOR YOU"
        rows.sort(key=lambda r: r["id"] != "new")          # New Arrivals always first (stable for the rest)
        self.send_json({"hero": hero, "heroKicker": kicker, "rows": [r for r in rows if r["items"]],
                        "limit": (parental or {}).get("maxRating") or "",
                        "ids": [t["id"] for t in items]})   # lets the app drop stale continue-watching entries

    # ---- MCP (agentic recommendations)
    def api_live_chat(self, lid, q):
        """Kick chat for a live channel; the TV polls this with ?since=<last seq>."""
        ch = db.live(lid)
        if not ch:
            return self.error(404, "not found")
        if ch.get("source", "kick") != "kick" or not ch.get("slug"):
            return self.send_json({"status": "none", "note": "This stream has no chat.", "messages": [], "seq": 0})
        try:
            since = int((q.get("since") or ["0"])[0])
        except ValueError:
            since = 0
        slug = re.sub(r"^(https?://)?(www\.)?kick\.com/", "", ch["slug"].strip()).strip("/").split("/")[0].lower()
        out = kick.poll(slug, since)
        if out["status"] == "ok" and not kick_lookup(ch["slug"]).get("isLive", True):
            out["note"] = "Channel is offline: no live chat."
        return self.send_json(out)

    def api_mcp(self):
        origin = self.headers.get("Origin", "")
        if origin and urllib.parse.urlparse(origin).hostname not in ("localhost", "127.0.0.1", "::1"):
            return self.send_json({"jsonrpc": "2.0", "id": None,
                                   "error": {"code": -32000, "message": "origin not allowed"}}, 403)   # DNS-rebinding guard
        msg = self.read_json()
        if msg is None:
            return self.send_json({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}, 400)
        if db.data["settings"].get("mcpEnabled", True) is False:   # switched off on the admin Agents tab
            if not isinstance(msg, dict) or msg.get("id") is None:
                self.send_response(202)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            return self.send_json({"jsonrpc": "2.0", "id": msg.get("id"), "error": {
                "code": -32001, "message": "NEXUS agent connections are switched off. Turn them on in the CDN admin "
                                           "(Agents tab)."}})
        resp, sid = recs_mcp.handle(msg, self.headers.get("Mcp-Session-Id", ""))
        if resp is None:                              # notifications / responses only
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = json.dumps(resp, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        if sid:
            self.send_header("Mcp-Session-Id", sid)
        self.end_headers()
        self.wfile.write(body)

    # ---- Agents tab: switch MCP access, connect Claude Desktop / Claude Code (agent_connect.py)
    def agent_connect_status(self):
        port = self.server.server_address[1]
        return {"enabled": db.data["settings"].get("mcpEnabled", True) is not False,
                "endpoint": agent_connect.endpoint(port),
                "desktop": agent_connect.desktop_status(port), "code": agent_connect.code_status(port),
                "run": agent_run.status(),
                "local": self.client_address[0] in ("127.0.0.1", "::1")}

    def api_agent_connect(self):
        body = self.read_json() or {}
        action = str(body.get("action") or "")
        port = self.server.server_address[1]
        if action == "test":
            return self.send_json(dict(agent_connect.self_test(port), status=self.agent_connect_status()))
        # everything else changes this Mac's settings or apps: only from the Mac itself, not the network
        if self.client_address[0] not in ("127.0.0.1", "::1"):
            m = f"Only from this Mac: open the admin at http://localhost:{port}/admin to change agent connections."
            return self.send_json({"ok": False, "message": m, "error": m}, 403)
        try:
            if action in ("enable", "disable"):
                with db.lock:
                    db.data["settings"]["mcpEnabled"] = action == "enable"
                    db.save()
                msg = "Agent connections are on." if action == "enable" else \
                    "Agent connections are off: MCP clients are refused until you turn them on again."
            elif action == "desktop-add":
                msg = agent_connect.desktop_connect(port)
            elif action == "desktop-remove":
                msg = agent_connect.desktop_disconnect()
            elif action == "code-add":
                msg = agent_connect.code_connect(port)
            elif action == "code-remove":
                msg = agent_connect.code_disconnect()
            elif action in ("run-refresh", "run-daily"):    # Claude Code headless, NEXUS tools only (agent_run.py)
                if db.data["settings"].get("mcpEnabled", True) is False:
                    raise RuntimeError("Agent connections are off: turn them on first")
                name = "refresh_recommendations" if action == "run-refresh" else "daily_refresh"
                text = recs_mcp._prompt(name, {})["messages"][0]["content"]["text"]
                agent_run.start(name, text, port)
                msg = "Claude is refreshing the recommendations…" if action == "run-refresh" else \
                    "Claude is running the daily refresh…"
            else:
                return self.error(400, "unknown action")
        except Exception as e:  # noqa: BLE001
            return self.send_json({"ok": False, "message": str(e), "status": self.agent_connect_status()})
        print(f"[agents] {action}: {msg}")
        return self.send_json({"ok": True, "message": msg, "status": self.agent_connect_status()})

    def api_viewer_state(self, q):
        vid = (q.get("viewer") or [""])[0][:64]
        v = viewers.get(vid) or {}
        return self.send_json({"viewer": vid, "myList": v.get("myList", []),
                               "ratings": {k: r["value"] for k, r in (v.get("ratings") or {}).items()},
                               "parental": viewers.parental(vid) if vid else {"maxRating": "", "hasPin": False, "lockedFor": 0},
                               "ratingLevels": mcp_recs.RATING_LEVELS})

    def api_viewer_write(self, action):
        raw = self.read_json() or {}
        canon = {"newpin": "newPin", "maxrating": "maxRating"}    # BrightScript may lowercase AA keys
        b = {canon.get(str(k).lower(), str(k).lower()): v for k, v in raw.items()} if isinstance(raw, dict) else {}
        vid = str(b.get("viewer") or "")[:64]
        if not vid:
            return self.error(400, "viewer is required")
        if action in ("list", "rate"):
            tid = str(b.get("id") or "")
            if not db.title(tid):
                return self.error(404, "unknown title")
            if action == "list":
                return self.send_json({"ok": True, "myList": viewers.toggle_list(vid, tid, bool(b.get("add")))})
            val = int(b.get("value") or 0)
            return self.send_json({"ok": True, "ratings": viewers.rate(vid, tid, val if val in (1, -1) else 0)})
        pin = str(b.get("pin") or "")
        ok, msg = viewers.check_pin(vid, pin)
        if not ok:
            return self.send_json({"ok": False, "error": msg}, 403)
        if action == "pin":                                   # just verify (e.g. before showing settings)
            return self.send_json({"ok": True})
        new_pin, limit = b.get("newPin"), b.get("maxRating")
        if new_pin is not None and not re.fullmatch(r"\d{4}", str(new_pin)):
            return self.error(400, "PIN must be 4 digits")
        if limit is not None and limit != "" and limit not in mcp_recs.RATING_LEVELS:
            return self.error(400, "unknown rating")
        if limit and new_pin is None and not viewers.parental(vid)["hasPin"]:
            return self.error(400, "set a PIN before choosing a rating limit")
        viewers.set_parental(vid, max_rating=limit, new_pin=str(new_pin) if new_pin is not None else None)
        return self.send_json({"ok": True, "parental": viewers.parental(vid)})

    def api_watch(self):
        b = self.read_json() or {}
        vid, tid = str(b.get("viewer") or "")[:64], str(b.get("titleId") or "")
        t = db.title(tid)
        if not vid or not t:
            return self.error(400, "viewer and a known titleId are required")
        viewers.watch(vid, str(b.get("name") or "")[:40], tid, str(b.get("episodeId") or ""),
                      float(b.get("position") or 0), float(b.get("duration") or 0), bool(b.get("finished")),
                      len(t.get("episodes", []) or []))
        self.send_json({"ok": True})

    def api_agents(self):
        titles = {t["id"]: t.get("title", t["id"]) for t in db.data["titles"]}
        out = []
        for vid, v in viewers.all().items():
            recs = v.get("recs") or {}
            out.append({"viewer": vid, "name": v.get("name", vid), "lastSeen": v.get("lastSeen", 0),
                        "myList": [titles.get(i, i) for i in v.get("myList", [])],
                        "likes": [titles.get(k, k) for k, r in (v.get("ratings") or {}).items() if r["value"] > 0],
                        "dislikes": [titles.get(k, k) for k, r in (v.get("ratings") or {}).items() if r["value"] < 0],
                        "parental": viewers.parental(vid),
                        "history": sorted([{"id": k, "title": titles.get(k, k), "progress": h.get("progress", 0), "last": h.get("last", 0)}
                                           for k, h in v.get("history", {}).items()], key=lambda x: -x["last"]),
                        "recs": dict(recs, items=[dict(i, title=titles.get(i["id"], i["id"])) for i in recs.get("items", [])]) if recs else None})
        out.sort(key=lambda x: -x["lastSeen"])
        with recs_mcp.lock:
            log = list(reversed(recs_mcp.log[-60:]))
            clients = list(recs_mcp.clients.values())[-10:]
        self.send_json({"endpoint": self.base + "/mcp", "bridge": os.path.join(ROOT, "mcp_stdio.py"), "viewers": out, "log": log, "clients": clients,
                        "announcement": viewers.shared("announcement"), "retroPicks": viewers.shared("retroPicks"), "trailersPicks": viewers.shared("trailersPicks"),
                        "nexustvPicks": viewers.shared("nexustvPicks")})   # lets the app drop stale continue-watching entries

    def api_catalog(self, q):
        typ = (q.get("type") or ["all"])[0].lower()
        sort = (q.get("filter") or q.get("sort") or ["popular"])[0].lower()
        genre = (q.get("genre") or ["all"])[0]
        _, parental = self.viewer_q(q)
        items = [t for t in self.all_public() if mcp_recs.allowed_for(t, parental)]
        if typ in ("movie", "series"):
            items = [t for t in items if t["type"] == typ]
        if genre and genre.lower() != "all":
            items = [t for t in items if genre.lower() in [g.lower() for g in t["genres"]]]
        try:                                            # Discover's Decade filter: 1990 = 1990-1999
            decade = int((q.get("decade") or ["0"])[0] or 0)
        except ValueError:
            decade = 0
        if decade:
            items = [t for t in items if int(t.get("year") or 0) // 10 * 10 == decade]
        if sort == "new":
            items = sorted(items, key=lambda t: (-is_new(t), -int(t.get("added") or 0)))
        elif sort == "featured":
            items = [t for t in items if "featured" in t["tags"]]
            items.sort(key=lambda t: -float(t.get("popularity") or 0))
        else:
            items.sort(key=lambda t: -float(t.get("popularity") or 0))
        self.send_json({"type": typ, "filter": sort, "genre": genre, "decade": decade, "count": len(items), "items": items})

    def api_playback(self, tid, q):
        t = db.title(tid)
        if not t:
            return self.error(404, "not found")
        if not mcp_recs.allowed_for(t, self.viewer_q(q)[1]):
            return self.error(403, "This title is above this TV's parental rating limit")
        ep_id = (q.get("episode") or [""])[0]
        src, duration, label = t.get("video", ""), int(t.get("runtime", 0)) * 60, t.get("title", "")
        subs = t.get("subtitles", [])
        if t.get("type") == "series":
            eps = t.get("episodes", [])
            ep = next((e for e in eps if e.get("id") == ep_id), eps[0] if eps else None)
            if not ep:
                return self.error(404, "series has no episodes")
            src, ep_id = ep.get("video", ""), ep.get("id")
            subs = ep.get("subtitles", [])
            duration = int(ep.get("durationSeconds") or int(ep.get("runtime", 0)) * 60)
            label = f"{t.get('title')} · S{ep.get('season', 1)}E{ep.get('episode', 1)} {ep.get('title', '')}"
        if t.get("durationSeconds") and t.get("type") != "series":
            duration = int(t["durationSeconds"])
        if not src:
            return self.error(404, "title has no video source")
        src_orig = src
        compat_used = False
        if (q.get("compat") or ["0"])[0] == "1":
            full = local_media(src)
            if full and os.path.exists(compat.CompatJobs.out_path_for(full)):
                src = rel_media(compat.CompatJobs.out_path_for(full))
                compat_used = True
        # adaptive streaming: the HLS ladder once it exists (H.264 + AAC, so no simulator copy needed)
        adaptive = None
        full_orig = local_media(src_orig)
        if full_orig and (q.get("hls") or ["1"])[0] != "0" and hls.enabled:
            ladder = hls.ready(full_orig)
            if ladder:
                src, compat_used = hls.master_rel(full_orig), False
                adaptive = {"levels": [{"height": r["height"], "width": r["width"], "bandwidth": r["bandwidth"]}
                                       for r in ladder["renditions"]]}
                top = ladder["renditions"][0]
                adaptive["media"] = {"container": "HLS fMP4", "width": top["width"], "height": top["height"],
                                     "fps": round(ladder.get("fps") or 0, 2) or None, "video": "H.264",
                                     "audio": "AAC" if ladder.get("audio") else "none", "channels": 2,
                                     "avgBitrate": top["average"], "duration": ladder.get("duration")}
            else:
                hls.ensure(full_orig, urgent=True)
                adaptive = {"levels": [], "preparing": hls.status(full_orig)}
        url = abs_url(self.base, src)
        tkey = trickplay.key_for(tid, ep_id if t.get("type") == "series" else "")
        trickplay.ensure(tkey, local_media(src_orig))
        ti = trickplay.info(tkey)
        trick = {"base": f"{self.base}/trick/{tkey}/", "interval": ti["interval"], "count": ti["count"]} if ti else None
        nxt = None
        if t.get("type") == "series":
            eps = sorted(t.get("episodes", []), key=lambda e: (int(e.get("season") or 1), int(e.get("episode") or 1)))
            i = next((k for k, e in enumerate(eps) if e.get("id") == ep_id), -1)
            if 0 <= i < len(eps) - 1:
                ne = eps[i + 1]
                nk = trickplay.key_for(tid, ne["id"])
                trickplay.ensure(nk, local_media(ne.get("video", "")))
                ni = trickplay.info(nk)
                nxt = {"episodeId": ne["id"], "season": ne.get("season", 1), "episode": ne.get("episode", 1),
                       "title": ne.get("title", ""),
                       "label": f"S{ne.get('season', 1)}E{ne.get('episode', 1)} · {ne.get('title', '')}",
                       "thumb": (f"{self.base}/trick/{nk}/{min(ni['count'] - 1, 12):05d}.jpg" if ni
                                 else abs_url(self.base, t.get("backdrop") or t.get("poster") or ""))}
        with db.lock:
            db.data["stats"]["plays"][tid] = db.data["stats"]["plays"].get(tid, 0) + 1
        self.send_json({
            "id": tid, "episodeId": ep_id, "title": label, "url": url,
            "streamFormat": stream_format(url), "duration": duration,
            "ads": build_ad_schedule(t, duration, self.base, self.viewer_q(q)[0]),
            "vmap": f"{self.base}/vmap/{tid}.xml" + (f"?viewer={urllib.parse.quote(self.viewer_q(q)[0])}" if self.viewer_q(q)[0] else ""),
            "subtitles": subtitle_payload(subs, self.base),
            "compatAudio": compat_used,
            "trick": trick, "next": nxt,
            "media": (adaptive or {}).get("media") or (media_info(local_media(src)) if local_media(src) else None),
            "adaptive": adaptive,
        })

    # ---- Radio: "live" relay. The stream starts at the broadcast position (fraction f of the file),
    # so players never have to seek into a long VBR MP3 (MP3 decoders resync on the next frame).
    _sizes = {}

    def radio_live_tune(self, ch, meta_only):
        """A live-stream station: the Roku plays the broadcaster's stream itself (no relay, nothing stored).
        meta=1 is the receiver's now-playing refresh, so it isn't counted as a play."""
        now = time.time()
        title, show = radio_now_playing(ch)
        prog = radio.live_programme(ch, now, now + 3600, title, show)
        stream, piece = ch["streamUrl"], False
        if is_simulator(self.client_address[0]):           # the simulator can't play an endless stream
            stream, piece = f"{self.base}/api/radio/live/{ch['id']}/piece.mp3", True
        if not meta_only:
            with db.lock:
                key = "radio:" + ch["id"]
                db.data["stats"]["plays"][key] = db.data["stats"]["plays"].get(key, 0) + 1
        self.send_json({
            "channel": dict({k: ch[k] for k in CHANNEL_EXTRAS if k in ch}, id=ch["id"], number=ch.get("number"),
                            name=ch["name"], color=ch.get("color")),
            "program": dict(self._prog(prog, now), url=ch["streamUrl"], streamFormat="mp3", item="",
                            license=prog["license"], fileDuration=0, stream=stream, piece=piece, remaining=0, live=True),
            "offset": 0, "fromStart": False, "next": None, "ads": [], "now": int(now), "live": True,
        })

    def radio_live_piece(self, sid):
        ch = radio.channel(sid)
        if not fast.is_live(ch):
            return self.error(404, "not a live station")
        data = live_relay.piece(sid, ch["streamUrl"], self.client_address[0])
        if not data:
            return self.error(502, live_relay.error(sid) or "the station sent nothing")
        self.send_response(200)
        self.cors()
        self.send_header("Content-Type", "audio/mpeg")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(data)

    def radio_stream(self, url, frac):
        if not radio.allowed(url):
            return self.error(404, "unknown programme")
        hdrs = {"User-Agent": music_mod.UA, "Accept": "*/*"}
        try:
            size = self._sizes.get(url)
            if not size:
                with https_get(url, timeout=30, headers=dict(hdrs, Range="bytes=0-0")) as r0:
                    size = int((r0.headers.get("Content-Range") or "/0").rsplit("/", 1)[-1] or 0)
                self._sizes[url] = size
            base = int(size * min(0.98, max(0.0, frac))) if size else 0
            total = size - base
            a, b, partial = 0, total - 1, False
            m = re.match(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
            if m and total > 0:
                partial = True
                if m.group(1):
                    a = int(m.group(1))
                    if m.group(2):
                        b = min(total - 1, int(m.group(2)))
                elif m.group(2):
                    a = max(0, total - int(m.group(2)))
                if a >= total:
                    self.send_response(416)
                    self.send_header("Content-Range", f"bytes */{total}")
                    self.end_headers()
                    return
            r = https_get(url, timeout=30, headers=dict(hdrs, Range=f"bytes={base + a}-{base + b}"))
        except urllib.error.HTTPError as e:
            return self.error(e.code, "upstream error")
        except Exception as e:  # noqa: BLE001
            return self.error(502, f"upstream failed: {e}")
        with r:
            self.send_response(206 if partial else 200)
            self.cors()
            self.send_header("Content-Type", "audio/mpeg")
            self.send_header("Content-Length", str(b - a + 1))
            self.send_header("Accept-Ranges", "bytes")
            if partial:
                self.send_header("Content-Range", f"bytes {a}-{b}/{total}")
            self.end_headers()
            if self.command == "HEAD":
                return
            res = "radio:" + urllib.parse.unquote(url.rsplit("/", 1)[-1])
            try:
                while True:
                    buf = r.read(CHUNK)
                    if not buf:
                        break
                    self.wfile.write(buf)
                    meter.add(self.client_address[0], res, "audio", len(buf))
            except (BrokenPipeError, ConnectionResetError):
                pass

    # ---- Music: range-forwarding audio relay (only for tracks of the listed shows)
    def music_stream(self, url, source=None):
        if not (source.allowed(url) if source else music.allowed(url)):
            return self.error(404, "unknown track")
        hdrs = {"User-Agent": music_mod.UA, "Accept": "*/*"}
        if self.headers.get("Range"):
            hdrs["Range"] = self.headers["Range"]
        try:
            r = https_get(url, timeout=30, headers=hdrs)
        except urllib.error.HTTPError as e:
            return self.error(e.code, "upstream error")
        except Exception as e:  # noqa: BLE001
            return self.error(502, f"upstream failed: {e}")
        with r:
            self.send_response(r.status)
            self.cors()
            self.send_header("Content-Type", r.headers.get("Content-Type", "audio/mpeg"))
            for h in ("Content-Length", "Content-Range", "Accept-Ranges"):
                if r.headers.get(h):
                    self.send_header(h, r.headers[h])
            if not r.headers.get("Accept-Ranges"):
                self.send_header("Accept-Ranges", "bytes")
            self.end_headers()
            if self.command == "HEAD":
                return
            res = "music:" + urllib.parse.unquote(url.rsplit("/", 1)[-1])
            try:
                while True:
                    buf = r.read(CHUNK)
                    if not buf:
                        break
                    self.wfile.write(buf)
                    meter.add(self.client_address[0], res, "audio", len(buf))
            except (BrokenPipeError, ConnectionResetError):
                pass

    # ---- Retro TV (FAST)
    @staticmethod
    def _prog(p, now=None):
        if not p:
            return None
        out = {k: p[k] for k in ("title", "show", "start", "end", "duration")}
        if p.get("date"):
            out["date"] = p["date"]
        if now:
            out["progress"] = round(max(0.0, min(1.0, (now - p["start"]) / max(1, p["end"] - p["start"]))), 3)
        return out

    def api_youtube_launch(self):
        body = self.read_json() or {}
        entry = next((e for e in db.data["youtube"] if e.get("id") == body.get("id")), None)
        vid = youtube.video_id((entry or {}).get("url", ""))
        if not vid:
            return self.error(404, "unknown YouTube stream")
        ip = self.client_address[0]
        try:                                            # the Roku reports its own LAN address
            cand = ipaddress.ip_address(str(body.get("ip") or ""))
            if cand.version == 4 and cand.is_private and not cand.is_loopback:
                ip = str(cand)
        except ValueError:
            pass
        res = youtube.launch(ip, vid)
        print(f"[youtube] launch {vid} on {ip}: {'ok' if res['ok'] else res.get('error')}")
        return self.send_json(dict(res, roku=ip, videoId=vid), 200 if res["ok"] else 502)

    def api_handoff(self):
        """Open a title that isn't in the catalogue in another Roku channel (see handoff.py)."""
        # BrightScript lower-cases unquoted object keys (contentId -> contentid): read keys case-blind
        body = {str(k).lower(): v for k, v in (self.read_json() or {}).items()}
        body["contentId"] = body.get("contentid")
        ip = self.client_address[0]
        try:                                            # the Roku reports its own LAN address
            cand = ipaddress.ip_address(str(body.get("ip") or ""))
            if cand.version == 4 and cand.is_private:
                ip = str(cand)
        except ValueError:
            pass
        action = body.get("action") if body.get("action") in ("open", "install", "search") else "open"
        res = handoff.handoff(ip, action, str(body.get("service") or ""), str(body.get("contentId") or ""),
                              str(body.get("title") or ""), body.get("year") or 0, str(body.get("kind") or "Film"))
        print(f"[handoff] {action} {body.get('service') or 'search'} '{body.get('title')}' "
              f"id={body.get('contentId') or '-'} on {ip}: {res.get('method') or res.get('error')} {res.get('ecp', '')}")
        return self.send_json(dict(res, roku=ip))

    def api_trailer_event(self, opening):
        """Trailer+: OK on a current trailer (opening=True) counts its genres for For You and opens it in the
        YouTube app on the Roku; a classic trailer watched at least half way posts /api/trailers/watched."""
        body = {str(k).lower(): v for k, v in (self.read_json() or {}).items()}
        viewer = str(body.get("viewer") or "")[:64]
        sched = str(body.get("schedid") or body.get("channel") or "")
        try:
            start = int(float(body.get("start") or 0))
        except (TypeError, ValueError):
            start = 0
        key, item = str(body.get("key") or ""), str(body.get("item") or "")
        install = opening and body.get("action") == "install"
        if key:                                         # rows screen: a card, not a guide slot
            it = trl.kc_item(key)
            prog = trl._program(it) if it else None
            if prog and not install:
                trl.record_genres(viewer, prog.get("genres"))
        elif item and sched:                            # a classic picked on the rows screen
            prog = trl.classic_program(sched, item)
            if prog:
                trl.record_genres(viewer, prog.get("genres") or (trl.channel(sched) or {}).get("genres") or [])
        else:
            prog = trl.find_program(sched, start) if sched and start else None
            if prog:
                trl.record_watch(viewer, sched, start)
        if not prog:
            return self.error(404, "that trailer is no longer listed")
        if not opening:
            return self.send_json({"ok": True})
        if not prog.get("youtube"):
            return self.error(400, "not a YouTube trailer")
        ip = self.client_address[0]
        try:                                            # the Roku reports its own LAN address
            cand = ipaddress.ip_address(str(body.get("ip") or ""))
            if cand.version == 4 and cand.is_private:
                ip = str(cand)
        except ValueError:
            pass
        # the same steps as the Discover hand-off (handoff.py): simulator? installed? then ECP launch / install
        info = {"title": prog["title"], "videoId": prog["youtube"], "duration": prog.get("duration"),
                "channelName": "YouTube", "roku": ip}
        if handoff.simulator(ip):
            res = {"ok": False, "simulator": True, "error": "The simulator can't open YouTube (a Roku can)"}
        elif install:
            try:
                handoff._ecp(ip, "/install/" + youtube.YOUTUBE_APP_ID, "POST")
                res = {"ok": True, "method": "install", "message": "Opening YouTube in the Channel Store"}
            except Exception as e:  # noqa: BLE001
                res = {"ok": False, "error": f"Couldn't open the Channel Store: {e}"}
        else:
            res = youtube.launch(ip, prog["youtube"])
            if res["ok"]:
                res.update(method="deeplink", message="Opening in YouTube")
            elif "isn't installed" in str(res.get("error")):
                res["notInstalled"] = True
        print(f"[trailers] {'install' if install else 'open'} '{prog['title']}' ({prog['youtube']}) on {ip}: "
              f"{res.get('method') or res.get('error')}")
        if res["ok"] and not install:
            with db.lock:
                key = "trailers:" + str(body.get("channel") or sched or "rows")
                db.data["stats"]["plays"][key] = db.data["stats"]["plays"].get(key, 0) + 1
        return self.send_json(dict(res, **info))

    def api_trailer_rows(self, q):
        viewer = self.viewer_q(q)[0]
        want = list((db.data.get("trailerWant") or {}).get(viewer) or [])
        r = trl.rows(viewer, want)
        wanted = set(want)
        for row in r["rows"]:
            for c in row["items"]:
                c["want"] = c["key"] in wanted
                c["thumb"] = self.base + c["thumb"]
        if r["hero"]:
            r["hero"]["thumb"] = self.base + r["hero"]["thumb"]
        self.send_json(r)

    def api_trailer_thumb(self, key):
        """Trailer thumbnails, mirrored once to data/trailer_thumbs (KinoCheck asks sites to host them)."""
        full = os.path.join(TRAILER_THUMBS, key + ".jpg")
        if not os.path.isfile(full):
            url = trl.thumb_url(key)
            if not url:
                return self.error(404, "unknown trailer")
            try:
                with https_get(url, timeout=12, headers={"Accept": "image/*"}) as r:
                    data = r.read(4_000_000)
            except Exception as e:  # noqa: BLE001
                return self.error(502, f"thumbnail fetch failed: {e}")
            os.makedirs(TRAILER_THUMBS, exist_ok=True)
            tmp = full + ".part"
            with open(tmp, "wb") as f:
                f.write(data)
            if len(data) > 60_000 and shutil.which("sips"):   # cards are 400 px wide: keep the Roku's downloads small
                subprocess.run(["sips", "-Z", "480", "-s", "format", "jpeg", "-s", "formatOptions", "80", tmp],
                               capture_output=True, timeout=20)
            os.replace(tmp, full)
        return self.serve_file(full, cache=True)

    def api_trailer_want(self):
        """Toggle Want to see on a current trailer; marking one counts its genres twice for For You."""
        body = {str(k).lower(): v for k, v in (self.read_json() or {}).items()}
        viewer, key = str(body.get("viewer") or "")[:64], str(body.get("key") or "")
        it = trl.kc_item(key)
        if not viewer or not it:
            return self.error(404, "unknown trailer")
        key = it.get("kc") or it["youtube"]
        on = body.get("want", body.get("on")) in (True, 1, "1", "true")
        with db.lock:
            lst = db.data.setdefault("trailerWant", {}).setdefault(viewer, [])
            if on and key not in lst:
                lst.insert(0, key)
            elif not on and key in lst:
                lst.remove(key)
            del lst[60:]
            db.save()
        if on:
            trl.record_genres(viewer, it.get("genres"), 2)
        return self.send_json({"ok": True, "key": key, "want": on})

    def api_fast_channels(self):
        now = time.time()
        out = []
        for c in tv.channels():
            cur, nxt = tv.now_next(c["id"], now)
            out.append({"id": c["id"], "number": c.get("number"), "name": c["name"], "color": c.get("color", "0x46637FFF"),
                        "now": self._prog(cur, now), "next": self._prog(nxt), "status": tv.status(c["id"]),
                        "pick": self._pick(c["id"])})
        self.send_json({"now": int(now), "channels": out})

    @staticmethod
    def _pick(cid):
        p = ((viewers.shared("retroPicks") or {}).get("picks") or {}).get(cid)
        if not p or p["end"] <= time.time():
            return None
        return {"title": p["title"], "start": p["start"], "end": p["end"], "reason": p["reason"],
                "at": time.strftime("%H:%M", time.localtime(p["start"]))}

    def api_fast_epg(self, q, eng=None):
        eng = eng or tv
        now = time.time()
        start = int(float((q.get("start") or [now])[0]))
        align = max(60, min(3600, int(float((q.get("align") or ["1800"])[0] or 1800))))
        start -= start % align                                   # the half hour (Trailer+: the five minutes)
        hours = min(12.0, float((q.get("hours") or ["3"])[0]))
        end = start + int(hours * 3600)
        chans = []
        viewer = self.viewer_q(q)[0]
        for c in eng.channels():
            progs = []
            cid = trl.for_viewer(viewer) if eng is trl and c.get("foryou") else c["id"]
            for p in eng.programmes_between(cid, start, end):
                d = self._prog(p)
                pk = retro_pick(c["id"], p, eng) if eng in (tv, nexustv, trl) else None
                if pk:
                    d["pick"] = pk["reason"]
                if p.get("youtube"):
                    d["youtube"] = True
                progs.append(d)
            extra = {}
            if eng is trl:
                extra = {"youtube": c.get("source") == "kinocheck", "schedId": cid}
                if c.get("foryou"):
                    g = trl.top_genres(viewer)
                    extra["tagline"] = ("Because you watch " + " & ".join(g[:2])) if g else "Most-viewed new trailers"
            chans.append(dict({k: c[k] for k in CHANNEL_EXTRAS if k in c}, **extra,
                              id=c["id"], number=c.get("number"), name=c["name"], color=c.get("color"),
                              programs=progs, status=eng.status(cid)))
        self.send_json({"now": int(now), "start": start, "end": end, "channels": chans})

    def api_fast_tune(self, cid, q, eng=None):
        eng = eng or tv
        ch = eng.channel(cid)
        if not ch:
            return self.error(404, "no such channel")
        if eng is radio and fast.is_live(ch):
            return self.radio_live_tune(ch, (q.get("meta") or [""])[0] == "1")
        if eng is trl and ch.get("source") == "kinocheck":
            return self.error(409, "This channel's trailers open in the YouTube app.")
        now = time.time()
        cur, nxt = eng.now_next(cid, now)
        pick = (q.get("item") or [""])[0] if eng is trl else ""
        if pick:                                        # rows screen: this trailer from the start, then the channel
            p = trl.classic_program(cid, pick)
            if not p:
                return self.error(404, "that trailer is no longer listed")
            nxt = cur
            cur = dict(p, start=int(now), end=int(now + p["duration"]))
        if not cur:
            st = eng.status(cid)
            msg = "This channel's line-up is still being built — try again in a minute." if st["building"] or not st["programs"] \
                else "Nothing scheduled right now."
            return self.error(503, msg)
        s = db.data["settings"]
        brk = (q.get("break") or ["0"])[0] == "1"
        ads = []
        # Retro TV: every programme may carry ads. Nexus TV: only programmes whose licence allows commercial
        # use (most of its shows are CC NonCommercial and stay ad-free). Radio never carries ads.
        ad_ok = eng is tv or (eng in (nexustv, trl) and ads_allowed(cur.get("license")))
        if ad_ok and s.get("adsEnabled", True):
            ctx = ad_context(None, self.viewer_q(q)[0])
            # Trailer+: a trailer lasts two minutes, so one short ad at most (TRAILER_AD_MAX seconds)
            short = eng is trl
            n_mid, n_pre = (1, 1) if short else (int(s.get("podSize", 1)), int(s.get("prerollPodSize", 1)))
            cap = TRAILER_AD_MAX if short else None
            if brk and s.get("midrollEnabled", True):
                ads = [ad_payload(a, self.base) for a in pick_ads(n_mid, ctx=ctx, max_len=cap)]
            elif not brk and s.get("prerollEnabled", True):
                ads = [ad_payload(a, self.base) for a in pick_ads(n_pre, ctx=ctx, max_len=cap)]
        with db.lock:
            key = eng.key + ":" + cid
            db.data["stats"]["plays"][key] = db.data["stats"]["plays"].get(key, 0) + 1
        self.send_json({
            "channel": dict({k: ch[k] for k in CHANNEL_EXTRAS if k in ch},
                            id=cid, number=ch.get("number"), name=ch["name"], color=ch.get("color")),
            "program": dict(self._prog(cur, now), url=cur["url"], streamFormat=cur.get("format") if eng is radio else "mp4",
                            item=cur["item"], license=cur["license"],
                            fileDuration=cur.get("fileDuration", cur["duration"]),
                            stream=(f"{self.base}/api/radio/stream/live.mp3?f={(now - cur['start']) / max(1.0, cur['duration']):.4f}&u="
                                    + urllib.parse.quote(cur["url"], safe="")) if eng is radio else None,
                            remaining=round(cur["end"] - now, 1)),
            "offset": round(cur.get("seek", 0) + max(0, now - cur["start"]), 1), "fromStart": bool(pick), "next": self._prog(nxt), "ads": ads, "now": int(now),
        })

    def api_subtitles(self, rel):
        """Parsed cues for an SRT/VTT file under media/ (or a remote URL)."""
        try:
            if re.match(r"^https?://", rel):
                with https_get(rel, timeout=10, headers={"Accept": "*/*"}) as r:
                    raw = r.read()
            else:
                full = os.path.realpath(os.path.join(ROOT, rel))
                if not full.startswith(os.path.realpath(MEDIA_DIR) + os.sep) or not os.path.isfile(full):
                    return self.error(404, "subtitle file not found")
                with open(full, "rb") as f:
                    raw = f.read()
        except Exception as e:  # noqa: BLE001
            return self.error(502, f"could not load subtitles: {e}")
        cues = parse_subtitles(decode_subtitle_bytes(raw))
        self.send_json({"count": len(cues), "cues": cues})

    def api_track(self, q=None):
        """Ad events from the app (POST JSON) or a VAST player (GET ?event=&adId=).
        impression, firstQuartile, midpoint, thirdQuartile, complete, skip (with `at` seconds).
        For skippable ads, `engagement` keeps [sum, count] of how much of the skippable part was watched
        (skip right at the skip point = 0, watched to the end = 1): the signal phase 2 learns from."""
        body = (self.read_json() if self.command == "POST" else None) or {}
        if q:
            body = CIDict(dict({k: v[0] for k, v in q.items() if v}, **body))
        ev, aid = body.get("event"), str(body.get("adId") or "")
        a = db.ad(aid) if aid else None
        if not a or ev not in ("impression", "firstQuartile", "midpoint", "thirdQuartile", "complete", "skip"):
            return self.send_json({"ok": True})
        st = db.data["stats"]
        viewer = str(body.get("viewer") or "")[:64]
        skip_after = int(a.get("skipAfter") or 0)
        dur = float(a.get("duration") or 10)
        with db.lock:
            def bump(key, n=1):
                st.setdefault(key, {})[aid] = st.setdefault(key, {}).get(aid, 0) + n
            if ev == "impression":
                bump("impressions")
                adrank.count_daily(st, viewer, aid)
                if skip_after:
                    bump("skippable")
            elif ev == "complete":
                bump("completes")
            elif ev == "skip":
                bump("skips")
            else:
                q3 = st.setdefault("quartiles", {}).setdefault(aid, [0, 0, 0])
                q3[["firstQuartile", "midpoint", "thirdQuartile"].index(ev)] += 1
            if skip_after and ev in ("skip", "complete") and dur > skip_after:
                if ev == "skip":
                    at = float(body.get("at") or skip_after)
                    frac = max(0.0, min(1.0, (at - skip_after) / (dur - skip_after)))
                    bump("skipAtSum", round(at, 1))
                else:
                    frac = 1.0
                e = st.setdefault("engagement", {}).setdefault(aid, [0.0, 0])
                e[0] = round(e[0] + frac, 3)
                e[1] += 1
        if ev == "impression":
            meter.impression()
        if ev in ("impression", "complete", "skip"):
            at = f" at {float(body.get('at') or 0):.1f}s" if ev == "skip" else ""
            print(f"[ads] {ev} {aid}{at} · {viewer or '-'}", flush=True)
        self.send_json({"ok": True})

    def api_ad_explain(self, q):
        """Admin "Why this ad?": every ad's filters and score for a title + viewer, as the smart picker sees it."""
        t = db.title((q.get("title") or [""])[0])
        viewer = (q.get("viewer") or [""])[0][:64]
        ctx = ad_context(t, viewer)
        with db.lock:
            rows = adrank.explain(ad_pool(), ctx, db.data["stats"])
        vs = [{"id": vid, "name": (v or {}).get("name") or vid,
               "maxRating": ((v or {}).get("parental") or {}).get("maxRating") or ""}
              for vid, v in (viewers.all() or {}).items()] if viewers else []
        self.send_json({"context": ctx, "rotation": db.data["settings"].get("rotation", "round-robin"),
                        "ads": rows, "viewers": vs, "tones": sorted(adrank.TONES), "categories": adrank.CATEGORIES,
                        "ratings": adrank.RATINGS})

    # ---- VAST / VMAP (interoperability, e.g. for Roku RAF on real devices)
    def vast(self, aid, viewer=""):
        a = db.ad(aid)
        if not a:
            return self.send_text('<?xml version="1.0" encoding="UTF-8"?><VAST version="3.0"/>', "application/xml")
        p = ad_payload(a, self.base)

        def hms(sec):
            sec = int(sec)
            return f"{sec // 3600:02d}:{(sec % 3600) // 60:02d}:{sec % 60:02d}"
        v = f"&viewer={urllib.parse.quote(viewer)}" if viewer else ""
        trk = f"{self.base}/api/track?adId={urllib.parse.quote(a['id'])}{v}&event="
        skip = f' skipoffset="{hms(p["skipAfter"])}"' if p["skipAfter"] else ""
        events = "".join(f'<Tracking event="{e}"><![CDATA[{trk}{e}]]></Tracking>'
                         for e in ("firstQuartile", "midpoint", "thirdQuartile", "complete", "skip"))
        x = f"""<?xml version="1.0" encoding="UTF-8"?>
<VAST version="3.0"><Ad id="{xml_escape(a['id'])}"><InLine>
<AdSystem>NEXUS CDN</AdSystem><AdTitle>{xml_escape(a.get('name', ''))}</AdTitle>
<Impression><![CDATA[{trk}impression]]></Impression>
<Creatives><Creative><Linear{skip}><Duration>{hms(p["duration"])}</Duration>
<TrackingEvents>{events}</TrackingEvents>
<MediaFiles><MediaFile delivery="progressive" type="video/mp4" width="1920" height="1080"><![CDATA[{p['url']}]]></MediaFile></MediaFiles>
</Linear></Creative></Creatives></InLine></Ad></VAST>"""
        self.send_text(x, "application/xml")

    def vmap(self, tid, viewer=""):
        t = db.title(tid)
        dur = int((t or {}).get("runtime", 0)) * 60
        s = build_ad_schedule(t, dur, self.base, viewer) if t else {"preroll": [], "midrolls": []}
        vq = f"?viewer={urllib.parse.quote(viewer)}" if viewer else ""
        breaks = []
        if s["preroll"]:
            breaks.append(("start", "preroll", s["preroll"][0]["id"]))
        for i, m in enumerate(s["midrolls"]):
            o = m["offset"]
            breaks.append((f"{o // 3600:02d}:{(o % 3600) // 60:02d}:{o % 60:02d}.000", f"midroll-{i + 1}", m["ads"][0]["id"]))
        body = "".join(
            f'<vmap:AdBreak timeOffset="{off}" breakType="linear" breakId="{bid}"><vmap:AdSource allowMultipleAds="true" followRedirects="true">'
            f'<vmap:AdTagURI templateType="vast3"><![CDATA[{self.base}/vast/{aid}.xml{vq}]]></vmap:AdTagURI></vmap:AdSource></vmap:AdBreak>'
            for off, bid, aid in breaks)
        self.send_text(f'<?xml version="1.0" encoding="UTF-8"?><vmap:VMAP xmlns:vmap="http://www.iab.net/videosuite/vmap" version="1.0">{body}</vmap:VMAP>',
                       "application/xml")

    # ---- live HLS relay
    def live_proxy_entry(self, lid):
        ch = db.live(lid)
        if not ch:
            return self.error(404, "not found")
        st = live_status(ch, self.base)
        if not st.get("upstream"):
            return self.error(503, st.get("note") or "stream offline")
        return self.hls_proxy(st["upstream"])

    def hls_proxy(self, url):
        if not re.match(r"^https?://", url or ""):
            return self.error(400, "bad url")
        try:
            r = https_get(url, timeout=10, headers={"Accept": "*/*", "Origin": "https://kick.com",
                                                     "Referer": "https://kick.com/"})
        except urllib.error.HTTPError as e:
            return self.error(e.code, "upstream error")
        except Exception as e:  # noqa: BLE001
            return self.error(502, f"upstream failed: {e}")
        with r:
            ctype = r.headers.get("Content-Type", "")
            final = r.geturl()
            if "mpegurl" in ctype.lower() or final.split("?")[0].endswith(".m3u8"):
                text = r.read().decode("utf-8", "replace")
                return self.send_text(self.rewrite_playlist(text, final), "application/vnd.apple.mpegurl")
            self.send_response(200)
            self.cors()
            self.send_header("Content-Type", ctype or "application/octet-stream")
            if r.headers.get("Content-Length"):
                self.send_header("Content-Length", r.headers["Content-Length"])
            else:
                self.send_header("Transfer-Encoding", "identity")
                self.close_connection = True
            self.end_headers()
            res = "live:" + urllib.parse.urlparse(url).netloc
            while True:
                buf = r.read(CHUNK)
                if not buf:
                    break
                self.wfile.write(buf)
                meter.add(self.client_address[0], res, "live", len(buf))

    def rewrite_playlist(self, text, base_url):
        def prox(u):
            return f"{self.base}/hlsproxy?u=" + urllib.parse.quote(urllib.parse.urljoin(base_url, u), safe="")
        out = []
        for line in text.splitlines():
            s = line.strip()
            if s and not s.startswith("#"):
                out.append(prox(s))
            elif 'URI="' in s:
                out.append(re.sub(r'URI="([^"]+)"', lambda m: f'URI="{prox(m.group(1))}"', line))
            else:
                out.append(line)
        return "\n".join(out) + "\n"

    # ---- admin API
    def api_files(self):
        files = []
        for kind, sub in UPLOAD_DIRS.items():
            d = os.path.join(MEDIA_DIR, sub)
            for name in sorted(os.listdir(d)) if os.path.isdir(d) else []:
                if name.startswith(".") or name.endswith(".part"):
                    continue
                p = os.path.join(d, name)
                files.append({"kind": kind, "path": f"media/{sub}/{name}", "size": os.path.getsize(p)})
        self.send_json({"files": files})

    def api_upload(self, q):
        kind = (q.get("kind") or ["video"])[0]
        name = os.path.basename((q.get("name") or ["upload.bin"])[0])
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", name) or "upload.bin"
        if kind not in UPLOAD_DIRS:
            return self.error(400, "kind must be video|ad|image|subtitle")
        d = os.path.join(MEDIA_DIR, UPLOAD_DIRS[kind])
        os.makedirs(d, exist_ok=True)
        # never overwrite: 'poster.jpg' uploaded for two titles must stay two files
        # (macOS file names are case-insensitive, so compare lower-case)
        existing = {f.lower() for f in os.listdir(d)}
        base, ext = os.path.splitext(name)
        k = 1
        while name.lower() in existing or (name + ".part").lower() in existing:
            k += 1
            name = f"{base}-{k}{ext}"
        dest = os.path.join(d, name)
        n = int(self.headers.get("Content-Length") or 0)
        tmp = dest + ".part"
        with open(tmp, "wb") as f:
            left = n
            while left > 0:
                buf = self.rfile.read(min(CHUNK, left))
                if not buf:
                    break
                f.write(buf)
                left -= len(buf)
        os.replace(tmp, dest)
        if kind == "video":
            hls.ensure(dest)                   # adaptive ladder (1080p/720p/480p/360p) in the background
        if kind in ("video", "ad") and name.lower().endswith((".mkv", ".webm")):
            return self.send_json(dict({"ok": True, "path": f"media/{UPLOAD_DIRS[kind]}/{name}", "size": n},
                                       **self.inspect_matroska(dest), compat=compat_check(dest)))
        if kind == "video" and name.lower().endswith((".mp4", ".m4v", ".mov")):
            c = compat_check(dest)
            warn = ["Audio is Dolby Digital only: plays on Roku; a simulator copy with AAC audio is being made."] if c.get("needed") else []
            return self.send_json({"ok": True, "path": f"media/{UPLOAD_DIRS[kind]}/{name}", "size": n, "compat": c, "warnings": warn})
        if kind == "subtitle":
            with open(dest, "rb") as f:
                text = decode_subtitle_bytes(f.read())
            cues = parse_subtitles(text)
            if not cues:
                os.remove(dest)
                return self.error(400, "no subtitle cues found - is this a valid .srt file?")
            with open(dest, "w", encoding="utf-8") as f:
                f.write(text)
            return self.send_json({"ok": True, "path": f"media/subtitles/{name}", "size": n, "cues": len(cues)})
        if kind == "image":
            # Roku only draws baseline JPEG / PNG / GIF / BMP: convert anything else (progressive JPEG,
            # WebP, JPEG XL, HEIC, AVIF, ...) and report it, so the artwork never shows up blank on the TV
            fix = roku_images.make_roku_safe(dest)
            name = os.path.basename(fix["path"])
            out = {"ok": True, "path": f"media/images/{name}", "size": os.path.getsize(fix["path"]), "format": fix.get("to") or fix["from"]}
            if fix.get("changed"):
                out["converted"] = fix["note"]
                out["warnings"] = [fix["note"]]
            elif fix.get("warning"):
                out["warnings"] = [fix["warning"]]
            return self.send_json(out)
        self.send_json({"ok": True, "path": f"media/{UPLOAD_DIRS[kind]}/{name}", "size": n})

    def hls_titles(self):
        out = []
        for t in db.data["titles"]:
            srcs = [("", t.get("video", ""))] + [(f"S{e.get('season', 1)}E{e.get('episode', 1)}", e.get("video", ""))
                                                for e in t.get("episodes", [])]
            for label, v in srcs:
                full = local_media(v)
                if full:
                    st = hls.status(full)
                    out.append({"id": t["id"], "title": (t.get("title", "") + " " + label).strip(), "video": v,
                                "state": st["state"], "progress": round(st.get("progress", 0), 3),
                                "levels": [f"{r['height']}p" for r in st.get("renditions", [])], "error": st.get("error")})
        return out

    def inspect_matroska(self, full):
        """Probe an MKV and pull out any embedded text subtitles as .srt files."""
        out = {}
        try:
            out["probe"] = mkv.probe(full)
        except Exception as e:  # noqa: BLE001
            return {"probe": None, "warnings": [f"Could not read this MKV: {e}"], "subtitles": []}
        try:
            sub_dir = os.path.join(MEDIA_DIR, "subtitles")
            os.makedirs(sub_dir, exist_ok=True)
            out["subtitles"] = mkv.extract_to_srt_files(full, sub_dir, "media/subtitles")
        except Exception as e:  # noqa: BLE001
            out["subtitles"] = []
            out["probe"]["warnings"].append(f"Embedded subtitles could not be extracted: {e}")
        out["warnings"] = out["probe"]["warnings"]
        out["duration"] = out["probe"]["duration"]
        return out

    def api_probe(self, rel):
        full = os.path.realpath(os.path.join(ROOT, rel))
        if not full.startswith(os.path.realpath(MEDIA_DIR) + os.sep) or not os.path.isfile(full):
            return self.error(404, "file not found")
        if not full.lower().endswith((".mkv", ".webm")):
            return self.send_json({"probe": None, "warnings": [], "subtitles": [], "compat": compat_check(full),
                                   "note": "only Matroska files are fully inspected"})
        return self.send_json(dict(self.inspect_matroska(full), compat=compat_check(full)))

    def api_mirror(self):
        """Download a remote video URL into media/videos so it is served locally."""
        body = self.read_json() or {}
        url, tid = body.get("url", ""), body.get("titleId")
        if not re.match(r"^https?://", url):
            return self.error(400, "url required")
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", os.path.basename(urllib.parse.urlparse(url).path)) or "video.mp4"
        dest = os.path.join(MEDIA_DIR, "videos", name)

        def worker():
            try:
                with https_get(url, timeout=30, headers={"Accept": "*/*"}) as r, open(dest + ".part", "wb") as f:
                    shutil.copyfileobj(r, f, CHUNK)
                os.replace(dest + ".part", dest)
                with db.lock:
                    t = db.title(tid) if tid else None
                    if t:
                        if t.get("video") == url:
                            t["video"] = f"media/videos/{name}"
                        for e in t.get("episodes", []):
                            if e.get("video") == url:
                                e["video"] = f"media/videos/{name}"
                        db.save()
                print(f"[mirror] done {url} -> {dest}")
            except Exception as e:  # noqa: BLE001
                print(f"[mirror] failed {url}: {e}")
        threading.Thread(target=worker, daemon=True).start()
        self.send_json({"ok": True, "started": True, "path": f"media/videos/{name}"})

    def admin_write(self, method, path, q):
        coll_map = {"titles": "titles", "ads": "ads", "live": "live"}
        m = re.match(r"^/api/admin/(titles|ads|live)(?:/([^/]+))?$", path)
        if path == "/api/admin/youtube" and method == "PUT":
            body = self.read_json()
            if not isinstance(body, dict) or not isinstance(body.get("items"), list):
                return self.error(400, "expected {items: [...]}")
            items, seen = [], set()
            for i, e in enumerate(body["items"]):
                vid = youtube.video_id(str(e.get("url") or ""))
                if not vid:
                    return self.error(400, f"item {i + 1}: not a YouTube video link")
                eid = str(e.get("id") or "")
                if not eid or eid in seen:
                    eid = f"yt-{int(time.time() * 1000) % 10**9}-{i}"
                seen.add(eid)
                items.append({"id": eid, "name": str(e.get("name") or "").strip()[:60],
                              "url": f"https://www.youtube.com/watch?v={vid}", "enabled": e.get("enabled", True) is not False})
            with db.lock:
                db.data["youtube"] = items
                db.save()
            return self.send_json({"ok": True, "items": items})
        if path in ("/api/admin/fast", "/api/admin/nexustv", "/api/admin/radio", "/api/admin/trailers") and method == "PUT":
            body = self.read_json()
            if not isinstance(body, dict) or not isinstance(body.get("channels"), list):
                return self.error(400, "expected {channels: [...]}")
            key = path.rsplit("/", 1)[1]
            eng = {"fast": tv, "nexustv": nexustv, "radio": radio, "trailers": trl}[key]
            with db.lock:
                db.data[key]["channels"] = [dict(c) for c in body["channels"]]
                if key == "radio":
                    renumber_radio()
                db.save()
            eng.warm()      # rebuild pools whose query changed
            return self.send_json({"ok": True})
        if path == "/api/admin/radio/live" and method == "PUT":
            body = self.read_json()
            if not isinstance(body, dict) or not isinstance(body.get("stations"), list):
                return self.error(400, "expected {stations: [...]}")
            out = []
            for i, c in enumerate(body["stations"]):
                sid = re.sub(r"[^a-z0-9-]", "", str(c.get("id") or c.get("name") or "").lower())[:40] or f"live{i + 1}"
                url = str(c.get("streamUrl") or "").strip()
                if url and not re.match(r"^https?://", url):
                    return self.error(400, f"{sid}: the stream URL must start with http:// or https://")
                out.append({"id": sid, "number": i + 1, "name": str(c.get("name") or sid)[:40],
                            "band": "AM" if str(c.get("band")).upper() == "AM" else "FM", "freq": str(c.get("freq") or "")[:6],
                            "kind": str(c.get("kind") or "music")[:12], "tagline": str(c.get("tagline") or "")[:80],
                            "streamUrl": url, "nowPlayingUrl": str(c.get("nowPlayingUrl") or "").strip(),
                            "enabled": c.get("enabled", True) is not False, "personalUse": True})
            with db.lock:
                db.data["radioLive"] = {"stations": out}
                renumber_radio()
                db.save()
            return self.send_json({"ok": True, "stations": out})
        if path == "/api/admin/shaper" and method == "PUT":
            body = self.read_json()
            if not isinstance(body, dict):
                return self.error(400, "bad json")
            cfg = shaper.update(body)
            print(f"[network lab] {'on' if cfg['enabled'] else 'off'} · {cfg['kbps']} kb/s · +{cfg['latencyMs']} ms · {cfg['target']}")
            return self.send_json(cfg)
        if path == "/api/admin/shaper/ramp" and method == "POST":
            body = self.read_json() or {}
            if body.get("stop"):
                return self.send_json(shaper.stop_ramp())
            if "target" in body:
                shaper.update({"target": body["target"]})
            cfg = shaper.start_ramp(body.get("fromKbps") or shaper.kbps, body.get("toKbps") or 500,
                                    body.get("stepPct") or 15, body.get("stepSec") or 30, body.get("upAgain", True))
            print(f"[network lab] staircase {cfg['ramp']['from']} -> {cfg['ramp']['to']} kb/s, "
                  f"-{cfg['ramp']['stepPct']}% every {cfg['ramp']['stepSec']} s")
            return self.send_json(cfg)
        if path == "/api/admin/kick" and method == "PUT":
            if self.client_address[0] not in ("127.0.0.1", "::1"):     # the client secret is entered on this Mac only
                return self.send_json({"ok": False, "error": "Open the admin at http://localhost to change Kick app credentials."}, 403)
            body = self.read_json()
            if not isinstance(body, dict):
                return self.error(400, "bad json")
            try:
                kick.update_cfg(body)
            except (TypeError, ValueError):
                return self.error(400, "bad webhook port")
            return self.send_json(dict(kick.status(), ok=True))
        if path == "/api/admin/settings" and method == "PUT":
            body = self.read_json()
            if not isinstance(body, dict):
                return self.error(400, "bad json")
            with db.lock:
                db.data["settings"].update(body)
                db.save()
            compat.PREFERRED_LANGUAGE = db.data["settings"].get("audioLanguage", "eng")
            hls.enabled = db.data["settings"].get("adaptiveStreaming", True) is not False
            return self.send_json(db.data["settings"])
        if path == "/api/admin/imdb" and method == "POST":
            body = self.read_json() or {}
            return self.send_json(imdb_ratings.start(db, https_get, body.get("only") or None))
        if path == "/api/admin/stats/reset" and method == "POST":
            with db.lock:
                db.data["stats"] = {"impressions": {}, "completes": {}, "plays": {}, "daily": db.data["stats"].get("daily", {})}
                db.save()
            return self.send_json({"ok": True})
        if not m:
            return self.error(404, "no route")
        coll, oid = coll_map[m.group(1)], m.group(2)
        if coll == "titles":
            # new or edited titles can bring new directors / actors: queue their filmographies
            threading.Timer(1.0, warm_people).start()
            threading.Timer(1.5, warm_hls).start()
        items = db.data[coll]
        with db.lock:
            if method == "DELETE" and oid:
                db.data[coll] = [i for i in items if i.get("id") != oid]
                db.save()
                return self.send_json({"ok": True})
            body = self.read_json()
            if not isinstance(body, dict):
                return self.error(400, "bad json")
            if coll == "ads":
                body.update(adrank.clean(body))     # targeting + skip fields in their proper types
            if method == "POST" and not oid:  # create
                body["id"] = slugify(body.get("id") or body.get("title") or body.get("name"))
                while any(i.get("id") == body["id"] for i in items):
                    body["id"] += "-" + uuid.uuid4().hex[:4]
                body.setdefault("added", int(time.time()))
                items.append(body)
                db.save()
                if coll == "ads":
                    ensure_sprites(body)
                return self.send_json(body, 201)
            if method == "PUT" and oid:  # replace
                for idx, i in enumerate(items):
                    if i.get("id") == oid:
                        body["id"] = oid
                        items[idx] = body
                        db.save()
                        return self.send_json(body)
                return self.error(404, "not found")
        return self.error(405, "method not allowed")


def warm_people():
    """Queue filmographies for every catalogue director and actor (the worker skips fresh ones)."""
    directors.warm([d["name"] for d in directors.catalog_directors(db.data["titles"])], https_get)
    actors = directors.catalog_actors(db.data["titles"])
    directors.set_hints(actors)
    directors.warm([a["name"] for a in actors], https_get, directors.ACTOR)


def catalog_videos():
    vids = [local_media(t.get("video", "")) for t in db.data["titles"] if t.get("type") != "series"]
    vids += [local_media(e.get("video", "")) for t in db.data["titles"] for e in t.get("episodes", [])]
    return [v for v in dict.fromkeys(vids) if v]


def warm_hls():
    """Queue an adaptive ladder for every catalogue video that doesn't have one yet (shortest first)."""
    hls.warm(sorted(catalog_videos(), key=lambda p: os.path.getsize(p)))


def main():
    global db
    ap = argparse.ArgumentParser(description="NEXUS local CDN")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=int(os.environ.get("NEXUS_PORT", 8787)))
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()
    for sub in UPLOAD_DIRS.values():
        os.makedirs(os.path.join(MEDIA_DIR, sub), exist_ok=True)
    db = DB(DB_PATH)
    global tv, music
    music = music_mod.Music(https_get, DATA_DIR, MEDIA_DIR)
    global viewers, recs_mcp
    viewers = mcp_recs.Viewers(os.path.join(DATA_DIR, "viewers.json"))
    recs_mcp = mcp_recs.RecsMCP(lambda: db.data["titles"], viewers, retro_guide)
    threading.Thread(target=music.build, daemon=True).start()
    tv = fast.FastEngine(db, https_get, os.path.join(DATA_DIR, "fast_cache.json"))   # Retro TV: replaced by Trailer+ in the app
    global trl
    trl = trailers_mod.TrailerEngine(db, https_get, os.path.join(DATA_DIR, "trailers_cache.json"))
    trl.warm()
    global nexustv
    nexustv = fast.FastEngine(db, https_get, os.path.join(DATA_DIR, "nexustv_cache.json"), key="nexustv",
                              defaults=fast.NEXUS_CHANNELS)
    nexustv.warm()
    global radio
    radio = fast.FastEngine(db, https_get, os.path.join(DATA_DIR, "radio_cache.json"), key="radio", defaults=fast.RADIO_CHANNELS,
                            live_key="radioLive")
    radio.channels()                                    # creates the radio config on a first run
    with db.lock:
        if renumber_radio():
            db.save()
    radio.warm()
    threading.Thread(target=roku_images.sweep, args=(os.path.join(MEDIA_DIR, "images"),), name="image-sweep", daemon=True).start()
    directors.set_contact(db.data["settings"].get("wikimediaContact", ""))
    warm_people()
    for ad in db.data["ads"]:
        ensure_sprites(ad)
    compat.PREFERRED_LANGUAGE = db.data["settings"].get("audioLanguage", "eng")
    trickplay.warm([(trickplay.key_for(t["id"]), local_media(t.get("video", ""))) for t in db.data["titles"] if t.get("type") != "series"]
                   + [(trickplay.key_for(t["id"], e["id"]), local_media(e.get("video", "")))
                      for t in db.data["titles"] for e in t.get("episodes", [])])
    hls.enabled = db.data["settings"].get("adaptiveStreaming", True) is not False
    warm_hls()
    global kick
    kick = kickchat.KickChat(db)
    kick.start_listener()
    srv = ThreadingHTTPServer((args.host, args.port), Handler)
    srv.daemon_threads = True
    try:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        lan = s.getsockname()[0]
    except OSError:
        lan = "127.0.0.1"
    print(f"""
  ███ NEXUS CDN running
      Admin UI : http://localhost:{args.port}/admin
      App API  : http://{lan}:{args.port}/api/home   (use this LAN address for a real Roku)
      MCP      : http://localhost:{args.port}/mcp     (recommendation agent: claude mcp add --transport http nexus <this URL>)
      Kick chat: webhook listener on port {kick.port()} ({'ready' if kick.configured() else 'set up in Admin > Live'}){' - ' + kick.listen_error if kick.listen_error else ''}
      Titles: {len(db.data['titles'])}  Ads: {len(db.data['ads'])}  Live channels: {len(db.data['live'])}
  Ctrl+C to stop.
""")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")


if __name__ == "__main__":
    main()
