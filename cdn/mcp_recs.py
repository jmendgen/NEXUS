"""NEXUS recommendations over MCP (Model Context Protocol, Streamable HTTP transport, JSON responses).

The CDN doesn't run an AI itself. Any MCP client — Claude Code, Claude Desktop (via mcp_stdio.py), or
another agent — connects to POST /mcp, reads the catalogue and a viewer's watch history through tools,
decides what to recommend and why, and calls `publish_recommendations`. The app shows the result as the
"Recommended for you" row on Home.

Standard library only. JSON-RPC 2.0 methods: initialize, notifications/*, ping, tools/list, tools/call,
prompts/list, prompts/get (MCP spec 2025-06-18).
"""
import hashlib
import hmac
import json
import os
import threading
import re
import time

# Age ratings from least to most restrictive. Unknown ratings count as the most restrictive.
RATING_LEVELS = ["G", "PG", "PG-13", "PG-16", "PG-18"]
KIDS_RATINGS = ["G", "PG", "PG-13"]       # the limits a Kids profile can have
KIDS_DEFAULT = "PG"
PROFILE_SEP = "~"
MAX_PROFILES = 6


def owner(vid):
    """The TV a viewer id belongs to ("<tv>~<profile>" -> "<tv>")."""
    return str(vid or "").split(PROFILE_SEP, 1)[0]


def profile_viewer(tv, pid):
    return tv if pid == "main" else f"{tv}{PROFILE_SEP}{pid}"


def rating_rank(r):
    r = (r or "").strip().upper()
    return RATING_LEVELS.index(r) if r in RATING_LEVELS else len(RATING_LEVELS) - 1


_THEME = re.compile(r"^because you (?:watched|liked|loved|enjoyed|finished|rated)\s+(.+?)[.!]?$", re.I)
NEUTRAL_HEADLINE = "Picked for you"


def _norm_title(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def _related(a, b):
    """Same director, or a shared genre other than the catch-all Drama."""
    da = {d.strip().lower() for d in re.split(r",|&| and ", a.get("director") or "") if d.strip()}
    db = {d.strip().lower() for d in re.split(r",|&| and ", b.get("director") or "") if d.strip()}
    ga = {g.lower() for g in a.get("genres") or []} - {"drama"}
    gb = {g.lower() for g in b.get("genres") or []} - {"drama"}
    return bool(da & db) or bool(ga & gb)


def fit_headline(headline, items, titles):
    """(headline, reason). Keeps a "Because you watched X" headline only when X is a catalogue title and
    every other pick relates to it; otherwise returns the neutral headline and why."""
    m = _THEME.match((headline or "").strip())
    if not m:
        return headline, ""
    want = _norm_title(m.group(1))
    src = next((t for t in titles.values() if _norm_title(t.get("title")) == want), None)
    if not src:                                       # tolerate small typos ("The Shinning")
        import difflib
        best = max(titles.values(), key=lambda t: difflib.SequenceMatcher(None, want, _norm_title(t.get("title"))).ratio(),
                   default=None)
        if best and difflib.SequenceMatcher(None, want, _norm_title(best.get("title"))).ratio() >= 0.85:
            src = best
    if not src:
        return NEUTRAL_HEADLINE, f"'{m.group(1)}' is not a catalogue title"
    off = [titles[i["id"]].get("title", i["id"]) for i in items
           if i["id"] in titles and i["id"] != src["id"] and not _related(src, titles[i["id"]])]
    if off:
        verb = "shares" if len(off) == 1 else "share"
        return NEUTRAL_HEADLINE, f"{', '.join(off)} {verb} no director or genre with {src.get('title')}"
    return headline, ""


def allowed_for(title, parental):
    """True when a title's age rating is within the viewer's limit (no limit = everything)."""
    limit = (parental or {}).get("maxRating") or ""
    return not limit or rating_rank(title.get("rating")) <= rating_rank(limit)


PROTOCOL = "2025-06-18"
SUPPORTED = ("2025-06-18", "2025-03-26", "2024-11-05")
SERVER_INFO = {"name": "nexus-recommendations", "title": "NEXUS Recommendations", "version": "1.0.0"}
HEADLINE_RULE = ("Headline rule: use 'Because you watched/liked X' only when every pick relates to X (same director, a shared genre other than Drama, or the same franchise). A row that mixes resumes, My List titles and a discovery pick gets a neutral headline such as 'Picked for you'.")
INSTRUCTIONS = ("You are the NEXUS recommendation agent for a personal VOD service. Call list_viewers, then for a viewer "
                "call get_viewer_profile, then search_catalog / get_title to find candidates they haven't finished. "
                "Lead with anything in progress (resume), prefer titles matching their genre and director affinities, "
                "avoid what they abandoned early, and include one discovery pick. Publish 4-8 items with "
                "publish_recommendations; each reason is shown on the TV, so keep it under 60 characters, specific "
                "and friendly. " + HEADLINE_RULE + " Only recommend ids returned by the tools. Treat thumbs-up titles as strong taste signals, "
                "never recommend thumbs-down titles, and respect each viewer's parental rating limit. Besides the "
                "per-viewer rows you can announce newly added titles on Home (list_new_titles, publish_announcement) "
                "and pick one programme per channel in the Retro TV and Nexus TV guides (get_retro_guide, "
                "publish_retro_picks; guide='trailers' (Trailer+, which replaced Retro TV) or 'nexustv').")


def _schema(props=None, required=None):
    return {"type": "object", "properties": props or {}, "required": required or [], "additionalProperties": False}


TOOLS = [
    {"name": "list_viewers", "title": "List viewers",
     "description": "Devices/viewers that have watched something, with when they were last active, how many titles "
                    "they've started and when their recommendations were last published.",
     "inputSchema": _schema(), "annotations": {"readOnlyHint": True}},
    {"name": "get_viewer_profile", "title": "Viewer profile",
     "description": "A viewer's watch history (completion per title and episode, last watched, abandoned titles) and "
                    "genre / director affinities derived from it.",
     "inputSchema": _schema({"viewer": {"type": "string", "description": "Viewer id from list_viewers"}}, ["viewer"]),
     "annotations": {"readOnlyHint": True}},
    {"name": "search_catalog", "title": "Search catalogue",
     "description": "Published VOD titles with compact metadata, most popular first. Filter by type and genre; "
                    "optionally drop titles a viewer has finished.",
     "inputSchema": _schema({"type": {"type": "string", "enum": ["any", "movie", "series"]},
                             "genre": {"type": "string"},
                             "exclude_finished_by": {"type": "string", "description": "Viewer id; also drops titles they rated thumbs-down or that are above their parental limit"}}),
     "annotations": {"readOnlyHint": True}},
    {"name": "get_title", "title": "Title details",
     "description": "Full metadata for one title: synopsis, cast, director, genres, rating, episodes.",
     "inputSchema": _schema({"id": {"type": "string"}}, ["id"]), "annotations": {"readOnlyHint": True}},
    {"name": "get_trending", "title": "Trending",
     "description": "What is popular on this CDN: editorial popularity plus how many viewers played each title this week.",
     "inputSchema": _schema(), "annotations": {"readOnlyHint": True}},
    {"name": "publish_recommendations", "title": "Publish recommendations",
     "description": "Publish the 'Recommended for you' row for a viewer (replaces their previous list). The first "
                    "item is also shown as the Home banner.",
     "inputSchema": _schema({
         "viewer": {"type": "string"},
         "headline": {"type": "string", "description": "Row title. 'Because you watched X' only when every pick relates "
                      "to X (director, a genre other than Drama, or franchise); otherwise a neutral one like "
                      "'Picked for you'. The CDN replaces a theme headline that doesn't fit its picks."},
         "items": {"type": "array", "minItems": 1, "maxItems": 12, "items": {
             "type": "object", "additionalProperties": False, "required": ["id", "reason"],
             "properties": {"id": {"type": "string"}, "reason": {"type": "string", "maxLength": 80}}}}},
         ["viewer", "items"]),
     "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True}},
    {"name": "list_new_titles", "title": "Newly added titles",
     "description": "Titles added to the catalogue in the last N days (newest first), and whether each one is in the "
                    "current Home announcement.",
     "inputSchema": _schema({"days": {"type": "integer", "minimum": 1, "maximum": 90}}),
     "annotations": {"readOnlyHint": True}},
    {"name": "publish_announcement", "title": "Announce new titles on Home",
     "description": "Publish the 'New on NEXUS' row shown on every viewer's Home screen (replaces the previous one). "
                    "Each blurb is shown on the TV banner: under 60 characters. Titles above a viewer's parental "
                    "limit are hidden for that viewer automatically.",
     "inputSchema": _schema({
         "headline": {"type": "string", "description": "Row title, e.g. 'Just added: Lynch double bill'"},
         "items": {"type": "array", "minItems": 1, "maxItems": 10, "items": {
             "type": "object", "additionalProperties": False, "required": ["id", "blurb"],
             "properties": {"id": {"type": "string"}, "blurb": {"type": "string", "maxLength": 80}}}},
         "days": {"type": "integer", "minimum": 1, "maximum": 30, "description": "How long to show it (default 7)"}},
         ["items"]),
     "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True}},
    {"name": "clear_announcement", "title": "Remove the Home announcement",
     "description": "Remove the 'New on NEXUS' row.", "inputSchema": _schema(),
     "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True}},
    {"name": "get_retro_guide", "title": "Retro TV / Nexus TV guide",
     "description": "Channels and upcoming programmes for the next N hours, with start times (local time and epoch "
                    "seconds) and each channel's current pick. guide='trailers' is Trailer+ (movie trailers by genre; the "
                    "app's guide), guide='nexustv' is Nexus TV's archive channels (Computers: computer and tech TV from the Internet Archive, NASA TV (NASA+ channels on Artemis, humans in space, the universe, the solar system, Earth, aeronautics, NASA history and NASA people, plus archive films of Apollo, the Shuttle and the ISS), European history (German, French, British, Spanish, Ancient Rome and Greece), aviation films and architecture (Bauhaus-era avant-garde, cities, home design, big structures, landmarks); ARD Live and NASA Live are live TV with no picks), guide='retro' "
                    "(default) is the old Retro TV, no longer shown in the app.",
     "inputSchema": _schema({"hours": {"type": "integer", "minimum": 1, "maximum": 24}, "guide": {"type": "string", "enum": ["retro", "nexustv", "trailers"], "description": "trailers = Trailer+, nexustv = Nexus TV (computers & tech), retro = old Retro TV (default)"}}),
     "annotations": {"readOnlyHint": True}},
    {"name": "publish_retro_picks", "title": "Publish Retro TV / Nexus TV picks",
     "description": "Highlight one upcoming programme per channel ('Pick'), shown in that guide with your reason. "
                    "Identify each programme by channel id and its start (epoch seconds from get_retro_guide with the "
                    "same guide). Replaces all previous picks for that guide only. guide='trailers', 'nexustv' or 'retro' (default, no longer shown in the app).",
     "inputSchema": _schema({"picks": {"type": "array", "minItems": 1, "maxItems": 20, "items": {
         "type": "object", "additionalProperties": False, "required": ["channel", "start", "reason"],
         "properties": {"channel": {"type": "string"}, "start": {"type": "integer"},
                        "reason": {"type": "string", "maxLength": 80}}}}, "guide": {"type": "string", "enum": ["retro", "nexustv", "trailers"], "description": "trailers = Trailer+, nexustv = Nexus TV (computers & tech), retro = old Retro TV (default)"}}, ["picks"]),
     "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True}},
    {"name": "clear_recommendations", "title": "Clear recommendations",
     "description": "Remove a viewer's Recommended row.",
     "inputSchema": _schema({"viewer": {"type": "string"}}, ["viewer"]),
     "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True}},
]

PROMPTS = [
    {"name": "refresh_recommendations", "title": "Refresh NEXUS recommendations",
     "description": "Build fresh 'Recommended for you' rows for every viewer (or one viewer).",
     "arguments": [{"name": "viewer", "description": "Optional viewer id; leave empty for all viewers", "required": False}]},
    {"name": "daily_refresh", "title": "Daily NEXUS refresh",
     "description": "The daily job: refresh every viewer's row, announce newly added titles and pick one programme "
                    "per channel in the Retro TV and Nexus TV guides.", "arguments": []},
]


class Viewers:
    """Per-viewer watch history + published recommendations, persisted to data/viewers.json."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        self.data = {"viewers": {}}
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    self.data = json.load(f)
            except (OSError, json.JSONDecodeError):
                pass
        self.data.setdefault("viewers", {})
        self._dirty = False
        threading.Thread(target=self._flusher, daemon=True).start()

    def _flusher(self):
        while True:
            time.sleep(3)
            if self._dirty:
                self.save()

    def save(self):
        with self.lock:
            self._dirty = False
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self.data, f, indent=1, ensure_ascii=False)
            os.replace(tmp, self.path)

    def get(self, vid, create=False, name=""):
        with self.lock:
            v = self.data["viewers"].get(vid)
            if v is None and create:
                v = self.data["viewers"][vid] = {"name": name or vid, "created": int(time.time()), "lastSeen": 0,
                                                 "history": {}, "recs": None}
            return v

    def watch(self, vid, name, tid, episode, position, duration, finished, episodes_total=0):
        """Record a progress beat from the app. Fractions are kept per title and per episode."""
        now = int(time.time())
        frac = 1.0 if finished else (max(0.0, min(1.0, position / duration)) if duration > 0 else 0.0)
        with self.lock:
            v = self.get(vid, create=True, name=name)
            if name:
                v["name"] = name
            if not v.get("adopted"):
                self.adopt_legacy(vid)
            v["lastSeen"] = now
            h = v["history"].setdefault(tid, {"progress": 0.0, "first": now, "last": 0, "plays": 0})
            if now - h.get("last", 0) > 1800:
                h["plays"] = h.get("plays", 0) + 1
            h["last"] = now
            if episode:
                eps = h.setdefault("episodes", {})
                eps[episode] = round(max(frac, eps.get(episode, 0.0)) if not finished else 1.0, 3)
                total = max(episodes_total, len(eps), 1)
                h["progress"] = round(sum(eps.values()) / total, 3)
                h["current"] = episode
            else:
                h["progress"] = round(1.0 if finished else max(frac, h.get("progress", 0.0)), 3)   # a rewatch never un-finishes
            self._dirty = True

    def touch(self, vid, name=""):
        with self.lock:
            v = self.get(vid, create=True, name=name)
            if name:
                v["name"] = name
            v["lastSeen"] = int(time.time())
            self._dirty = True
            self.adopt_legacy(vid)

    # ---- duplicate viewers (one TV that got a new id after each sideload)
    @staticmethod
    def stable(vid):
        """"tvd-" ids are derived from the Roku's publisher id and survive re-installs; "tv-" ids were random."""
        return str(vid).startswith("tvd-") or PROFILE_SEP in str(vid)

    def adopt_legacy(self, vid):
        """The first time a stable id shows up, fold in the old random-id viewers with the same device name
        (earlier builds on the same TV). Returns the ids merged. Runs once per stable viewer."""
        with self.lock:
            v = self.data["viewers"].get(vid)
            if not v or not self.stable(vid) or v.get("adopted") or PROFILE_SEP in str(vid):
                return []
            olds = [k for k, o in self.data["viewers"].items()
                    if k != vid and not self.stable(k) and (o.get("name") or "") == (v.get("name") or "")]
            for k in sorted(olds, key=lambda k: self.data["viewers"][k].get("lastSeen", 0)):
                self.merge(k, vid)
            v["adopted"] = int(time.time())
            self._dirty = True
        if olds:
            print(f"[viewers] {vid} took over {len(olds)} earlier id(s) of '{v.get('name')}': {', '.join(olds)}", flush=True)
        return olds

    def merge(self, src, dst):
        """Move everything of viewer `src` into `dst` and delete `src`. Watch history keeps the furthest
        progress, ratings the newest vote, My List both lists, parental controls dst's (or src's if dst has
        none), recommendations the newest set."""
        with self.lock:
            vs = self.data["viewers"]
            a, b = vs.get(src), vs.get(dst)
            if a is None or b is None or src == dst:
                return False
            hist = b.setdefault("history", {})
            for tid, h in (a.get("history") or {}).items():
                if tid not in hist:
                    hist[tid] = h
                    continue
                m = hist[tid]
                eps = m.setdefault("episodes", {}) if (m.get("episodes") or h.get("episodes")) else None
                if eps is not None:
                    for e, f in (h.get("episodes") or {}).items():
                        eps[e] = max(f, eps.get(e, 0.0))
                m["progress"] = max(m.get("progress", 0.0), h.get("progress", 0.0))
                m["first"] = min(m.get("first") or h.get("first", 0), h.get("first") or m.get("first", 0))
                if h.get("last", 0) > m.get("last", 0):
                    m["last"] = h["last"]
                    if h.get("current"):
                        m["current"] = h["current"]
                m["plays"] = m.get("plays", 0) + h.get("plays", 0)
            rt = b.setdefault("ratings", {})
            for tid, r in (a.get("ratings") or {}).items():
                if tid not in rt or r.get("t", 0) > rt[tid].get("t", 0):
                    rt[tid] = r
            b["myList"] = (b.get("myList") or []) + [t for t in (a.get("myList") or []) if t not in (b.get("myList") or [])]
            if not (b.get("parental") or {}).get("pinHash") and not (b.get("parental") or {}).get("maxRating") and a.get("parental"):
                b["parental"] = a["parental"]
            ra, rb = a.get("recs") or {}, b.get("recs") or {}
            if ra and float(ra.get("published") or 0) > float(rb.get("published") or 0):
                b["recs"] = ra
            b["created"] = min(b.get("created") or a.get("created", 0), a.get("created") or b.get("created", 0))
            b["lastSeen"] = max(b.get("lastSeen", 0), a.get("lastSeen", 0))
            b.setdefault("mergedFrom", []).append(src)
            del vs[src]
            self._dirty = True
            return True

    def delete(self, vid):
        """Remove a viewer and everything stored for it (history, ratings, My List, recommendations)."""
        with self.lock:
            if self.data["viewers"].pop(vid, None) is None:
                return False
            self._dirty = True
            return True

    # ---- My List, ratings, parental controls (per TV / viewer)
    def toggle_list(self, vid, tid, add):
        with self.lock:
            v = self.get(vid, create=True)
            lst = [x for x in v.get("myList", []) if x != tid]
            if add:
                lst.insert(0, tid)
            v["myList"] = lst[:100]
            self._dirty = True
            return v["myList"]

    def rate(self, vid, tid, value):
        with self.lock:
            v = self.get(vid, create=True)
            r = v.setdefault("ratings", {})
            if value in (1, -1):
                r[tid] = {"value": value, "t": int(time.time())}
            else:
                r.pop(tid, None)
            self._dirty = True
            return {k: x["value"] for k, x in r.items()}

    @staticmethod
    def _hash(pin, salt):
        return hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), 50000).hex()

    def parental(self, vid):
        v = self.get(vid) or {}
        p = v.get("parental") or {}
        pp = (self.get(owner(vid)) or {}).get("parental") or {}          # the PIN is the TV's (shared by its profiles)
        mr = p.get("maxRating") or ""
        if v.get("kind") == "kids" and not mr:
            mr = KIDS_DEFAULT
        return {"maxRating": mr, "hasPin": bool(pp.get("pinHash")),
                "lockedFor": max(0, int(pp.get("lockedUntil", 0) - time.time())), "kids": v.get("kind") == "kids"}

    def check_pin(self, vid, pin):
        """Returns (ok, error). Five wrong tries lock PIN entry for five minutes. A profile uses its TV's PIN."""
        vid = owner(vid)
        with self.lock:
            v = self.get(vid, create=True)
            p = v.setdefault("parental", {})
            if not p.get("pinHash"):
                return True, ""
            if p.get("lockedUntil", 0) > time.time():
                return False, f"Too many wrong PINs. Try again in {int(p['lockedUntil'] - time.time()) // 60 + 1} min"
            if hmac.compare_digest(self._hash(str(pin), p["salt"]), p["pinHash"]):
                p["fails"] = 0
                self._dirty = True
                return True, ""
            p["fails"] = p.get("fails", 0) + 1
            if p["fails"] >= 5:
                p["fails"], p["lockedUntil"] = 0, time.time() + 300
            self._dirty = True
            return False, "Wrong PIN"

    def set_parental(self, vid, max_rating=None, new_pin=None):
        with self.lock:
            if new_pin is not None:                                   # the TV's PIN
                pp = self.get(owner(vid), create=True).setdefault("parental", {})
                pp["salt"] = os.urandom(16).hex()
                pp["pinHash"] = self._hash(new_pin, pp["salt"])
                pp.pop("fails", None)
            if max_rating is not None:
                v = self.get(vid, create=True)
                if v.get("kind") == "kids" and max_rating not in KIDS_RATINGS:
                    max_rating = KIDS_DEFAULT                          # a Kids profile always has a children's limit
                v.setdefault("parental", {})["maxRating"] = max_rating
            self._dirty = True

    # ---- profiles: each TV can hold several; profile "main" is the TV's own viewer record (its history stays),
    # the others are viewers "<tv>~<id>" with their own history, My List, ratings, limit and recommendations
    def profiles(self, tv):
        with self.lock:
            v = self.get(tv) or {}
            lst = v.get("profiles") or [{"id": "main", "name": v.get("profileName") or "Me", "kind": "adult", "avatar": "fox"}]
            out = []
            for p in lst:
                vid = profile_viewer(tv, p["id"])
                out.append(dict(p, viewer=vid, maxRating=self.parental(vid)["maxRating"],
                                lastSeen=(self.get(vid) or {}).get("lastSeen", 0)))
            return out

    def _materialize(self, tv):
        v = self.get(tv, create=True)
        if not v.get("profiles"):
            v["profiles"] = [{"id": "main", "name": v.get("profileName") or "Me", "kind": "adult", "avatar": "fox"}]
        return v

    def add_profile(self, tv, name, kind, avatar):
        with self.lock:
            v = self._materialize(tv)
            if len(v["profiles"]) >= MAX_PROFILES:
                raise ValueError(f"A TV can have up to {MAX_PROFILES} profiles")
            pid = "p" + os.urandom(3).hex()
            kind = "kids" if kind == "kids" else "adult"
            v["profiles"].append({"id": pid, "name": (name or avatar or "Profile")[:20], "kind": kind, "avatar": avatar or "owl"})
            vid = profile_viewer(tv, pid)
            self.data["viewers"][vid] = {"name": (name or avatar or "Profile")[:20], "created": int(time.time()), "lastSeen": 0,
                                         "history": {}, "recs": None, "kind": kind, "profileOf": tv, "adopted": int(time.time()),
                                         "parental": {"maxRating": KIDS_DEFAULT} if kind == "kids" else {}}
            self._dirty = True
            return [p for p in self.profiles(tv) if p["id"] == pid][0]

    def update_profile(self, tv, pid, name=None, kind=None, avatar=None, max_rating=None):
        with self.lock:
            v = self._materialize(tv)
            p = next((x for x in v["profiles"] if x["id"] == pid), None)
            if not p:
                return None
            vid = profile_viewer(tv, pid)
            rec = self.get(vid, create=True)
            if name:
                p["name"] = name[:20]
                if pid == "main":
                    v["profileName"] = p["name"]
                else:
                    rec["name"] = p["name"]
            if avatar:
                p["avatar"] = avatar
            if kind in ("adult", "kids"):
                p["kind"] = kind
                rec["kind"] = kind
                if kind == "kids" and (rec.get("parental") or {}).get("maxRating") not in KIDS_RATINGS:
                    rec.setdefault("parental", {})["maxRating"] = KIDS_DEFAULT
            if max_rating is not None:
                self.set_parental(vid, max_rating=max_rating)
            self._dirty = True
            return [x for x in self.profiles(tv) if x["id"] == pid][0]

    def delete_profile(self, tv, pid):
        with self.lock:
            v = self.get(tv) or {}
            if pid == "main" or not any(x["id"] == pid for x in v.get("profiles") or []):
                return False
            v["profiles"] = [x for x in v["profiles"] if x["id"] != pid]
            self.data["viewers"].pop(profile_viewer(tv, pid), None)
            self._dirty = True
            return True

    def is_kids(self, vid):
        return bool(vid) and (self.get(vid) or {}).get("kind") == "kids"

    def reset_parental(self, vid):
        with self.lock:
            v = self.get(vid)
            if v is not None:
                v.pop("parental", None)
                self._dirty = True

    def set_shared(self, key, value):
        """Agent output that isn't per viewer: the Home announcement and Retro TV picks."""
        with self.lock:
            self.data[key] = value
            self._dirty = True

    def shared(self, key):
        with self.lock:
            return json.loads(json.dumps(self.data.get(key))) if self.data.get(key) is not None else None

    def set_recs(self, vid, recs):
        with self.lock:
            v = self.get(vid, create=True)
            v["recs"] = recs
            self._dirty = True

    def all(self):
        with self.lock:
            return json.loads(json.dumps(self.data["viewers"]))


PICK_KEYS = {"retro": "retroPicks", "nexustv": "nexustvPicks", "trailers": "trailersPicks"}   # shared store per guide


class RecsMCP:
    """`catalog()` returns the raw published titles; `viewers` is a Viewers store."""

    def __init__(self, catalog, viewers, guide=None):
        self.catalog = catalog
        self.viewers = viewers
        self.guide = guide              # guide(hours, which) -> [{channel, name, number, programmes: [...]}]
        self.log = []                   # recent tool calls (admin "Agents" tab)
        self.clients = {}               # session id -> client info
        self.lock = threading.Lock()

    # ------------------------------------------------------------------ helpers
    def _titles(self):
        return {t["id"]: t for t in self.catalog() if t.get("type") in ("movie", "series") and t.get("published", True)}

    @staticmethod
    def _compact(t):
        return {"id": t["id"], "title": t["title"], "type": t["type"], "year": t.get("year"),
                "genres": t.get("genres", []), "director": t.get("director", ""), "rating": t.get("rating", ""),
                "imdb": t.get("imdb", ""), "popularity": t.get("popularity", 0), "tags": t.get("tags", []),
                "runtimeMin": t.get("runtime", 0), "episodes": len(t.get("episodes", []) or []),
                "synopsis": (t.get("description") or "")[:200]}

    def _viewer(self, viewer):
        v = self.viewers.get(viewer)
        if v is None:
            known = ", ".join(self.viewers.all().keys()) or "none yet — play something in the app first"
            raise ValueError(f"unknown viewer '{viewer}'. Known viewers: {known}")
        return v

    @staticmethod
    def _ep_label(t, eid):
        for e in t.get("episodes", []) or []:
            if e.get("id") == eid:
                return f"S{e.get('season', 1)}E{e.get('episode', 1)} {e.get('title', '')}".strip()
        return eid

    # ------------------------------------------------------------------ tools
    def list_viewers(self):
        out = []
        for vid, v in self.viewers.all().items():
            recs = v.get("recs") or {}
            out.append({"viewer": vid, "name": v.get("name", vid), "titlesStarted": len(v.get("history", {})),
                        "profile": "kids" if v.get("kind") == "kids" else "adult",
                        "lastSeen": time.strftime("%Y-%m-%d %H:%M", time.localtime(v.get("lastSeen", 0))),
                        "recommendationsPublished": time.strftime("%Y-%m-%d %H:%M", time.localtime(recs["published"]))
                        if recs.get("published") else None})
        out.sort(key=lambda x: x["lastSeen"], reverse=True)
        return {"viewers": out}

    def get_viewer_profile(self, viewer):
        v = self._viewer(viewer)
        titles = self._titles()
        watched, genre_w, dir_w = [], {}, {}
        now = time.time()
        for tid, h in sorted(v.get("history", {}).items(), key=lambda kv: -kv[1].get("last", 0)):
            t = titles.get(tid)
            if not t:
                continue
            p = float(h.get("progress", 0))
            if p >= 0.9:
                state = "finished"
            elif p < 0.25 and now - h.get("last", 0) > 86400 and not h.get("episodes"):
                state = "abandoned"
            else:
                state = "in progress"
            weight = {"finished": 1.0, "in progress": 0.6, "abandoned": -0.5}[state]
            for g in t.get("genres", []):
                genre_w[g] = round(genre_w.get(g, 0) + weight, 2)
            if t.get("director") and t["director"] != "NEXUS Studio":
                dir_w[t["director"]] = round(dir_w.get(t["director"], 0) + weight, 2)
            rec = {"id": tid, "title": t["title"], "type": t["type"], "progress": round(p, 2), "state": state,
                   "plays": h.get("plays", 1), "lastWatched": time.strftime("%Y-%m-%d %H:%M", time.localtime(h.get("last", 0)))}
            if h.get("episodes"):
                rec["episodes"] = {self._ep_label(t, k): val for k, val in h["episodes"].items()}
                rec["currentEpisode"] = self._ep_label(t, h.get("current", ""))
                rec["episodesInSeries"] = len(t.get("episodes", []) or [])
            watched.append(rec)
        liked, disliked = [], []
        for tid, r in (v.get("ratings") or {}).items():
            t = titles.get(tid)
            if not t:
                continue
            (liked if r["value"] > 0 else disliked).append({"id": tid, "title": t["title"]})
            w = 1.0 if r["value"] > 0 else -1.0             # an explicit thumb outweighs viewing time
            for g in t.get("genres", []):
                genre_w[g] = round(genre_w.get(g, 0) + w, 2)
            if t.get("director") and t["director"] != "NEXUS Studio":
                dir_w[t["director"]] = round(dir_w.get(t["director"], 0) + w, 2)
        my_list = [{"id": tid, "title": titles[tid]["title"]} for tid in v.get("myList", []) if tid in titles]
        limit = (v.get("parental") or {}).get("maxRating") or (KIDS_DEFAULT if v.get("kind") == "kids" else "")
        recs = v.get("recs") or {}
        return {"viewer": viewer, "name": v.get("name", viewer), "history": watched,
                "profile": "kids" if v.get("kind") == "kids" else "adult",
                "thumbsUp": liked, "thumbsDown": disliked, "myList": my_list,
                "parentalLimit": limit or None,
                "genreAffinity": dict(sorted(genre_w.items(), key=lambda kv: -kv[1])),
                "directorAffinity": dict(sorted(dir_w.items(), key=lambda kv: -kv[1])),
                "currentRecommendations": recs.get("items", []),
                "note": "progress = fraction watched (series: across all episodes); abandoned = under 25% and untouched "
                        "for a day. Affinities include thumbs (+1/-1). myList = titles the viewer saved to watch later. "
                        "parentalLimit = highest age rating this viewer may see (null = no limit). profile = kids: a child's "
                        "profile on a shared TV; pick only titles suitable for children."}

    def search_catalog(self, type="any", genre="", exclude_finished_by=""):
        hist, parental, thumbs_down = {}, None, set()
        if exclude_finished_by:
            v = self._viewer(exclude_finished_by)
            hist, parental = v.get("history", {}), v.get("parental")
            thumbs_down = {k for k, r in (v.get("ratings") or {}).items() if r["value"] < 0}
        out = []
        for t in self._titles().values():
            if not allowed_for(t, parental) or t["id"] in thumbs_down:
                continue
            if type in ("movie", "series") and t["type"] != type:
                continue
            if genre and genre.lower() not in [g.lower() for g in t.get("genres", [])]:
                continue
            if hist.get(t["id"], {}).get("progress", 0) >= 0.9:
                continue
            out.append(self._compact(t))
        out.sort(key=lambda x: -float(x["popularity"] or 0))
        return {"count": len(out), "titles": out}

    def get_title(self, id):
        t = self._titles().get(id)
        if not t:
            raise ValueError(f"unknown title id '{id}' — use search_catalog for valid ids")
        d = self._compact(t)
        d.update(synopsis=t.get("description", ""), cast=t.get("cast", []), language=t.get("language", ""),
                 subtitles=[s.get("label") for s in t.get("subtitles", [])],
                 episodeList=[{"id": e.get("id"), "season": e.get("season"), "episode": e.get("episode"),
                               "title": e.get("title"), "runtimeMin": e.get("runtime")} for e in t.get("episodes", []) or []])
        return d

    def get_trending(self):
        plays = {}
        for v in self.viewers.all().values():
            for tid, r in v.get("history", {}).items():
                if time.time() - r.get("last", 0) < 7 * 86400:
                    plays[tid] = plays.get(tid, 0) + 1
        items = [{"id": t["id"], "title": t["title"], "popularity": t.get("popularity", 0),
                  "viewersThisWeek": plays.get(t["id"], 0)} for t in self._titles().values()]
        items.sort(key=lambda x: (-x["viewersThisWeek"], -float(x["popularity"] or 0)))
        return {"trending": items}

    def publish_recommendations(self, viewer, items, headline="Recommended for you"):
        """Publish a viewer's row. A "Because you watched X" headline is replaced by a neutral one when some
        picks have nothing to do with X (see fit_headline)."""
        v = self._viewer(viewer)
        titles = self._titles()
        bad = [i.get("id") for i in items if i.get("id") not in titles]
        if bad:
            raise ValueError(f"unknown title ids: {', '.join(map(str, bad))} — use search_catalog for valid ids")
        blocked = [i["id"] for i in items if not allowed_for(titles[i["id"]], v.get("parental"))]
        if blocked:
            raise ValueError(f"above this viewer's parental limit ({v['parental']['maxRating']}): {', '.join(blocked)}")
        clean, seen = [], set()
        for i in items:
            if i["id"] in seen:
                continue
            seen.add(i["id"])
            clean.append({"id": i["id"], "reason": " ".join(str(i.get("reason", "")).split())[:80]})
        head, why = fit_headline(" ".join((headline or "").split())[:60] or "Recommended for you", clean, titles)
        recs = {"headline": head, "items": clean, "published": int(time.time()), "by": self._current_client()}
        self.viewers.set_recs(viewer, recs)
        note = "The row appears on the viewer's Home screen the next time it loads."
        if why:
            note = f"Headline changed to '{head}': {why}. " + note
        return {"ok": True, "viewer": viewer, "count": len(clean), "headline": recs["headline"], "note": note}

    def list_new_titles(self, days=14):
        since = time.time() - days * 86400
        ann = self.viewers.shared("announcement") or {}
        announced = {i["id"] for i in ann.get("items", [])}
        out = [dict(self._compact(t), added=time.strftime("%Y-%m-%d %H:%M", time.localtime(t.get("added", 0))),
                    announced=t["id"] in announced)
               for t in self._titles().values() if t.get("added", 0) >= since]
        out.sort(key=lambda x: x["added"], reverse=True)
        return {"days": days, "count": len(out), "titles": out,
                "currentAnnouncement": {"headline": ann.get("headline"), "expires": time.strftime(
                    "%Y-%m-%d %H:%M", time.localtime(ann["expires"]))} if ann else None}

    def publish_announcement(self, items, headline="New on NEXUS", days=7):
        titles = self._titles()
        bad = [i.get("id") for i in items if i.get("id") not in titles]
        if bad:
            raise ValueError(f"unknown title ids: {', '.join(map(str, bad))} — use list_new_titles for valid ids")
        clean, seen = [], set()
        for i in items:
            if i["id"] not in seen:
                seen.add(i["id"])
                clean.append({"id": i["id"], "reason": " ".join(str(i.get("blurb", "")).split())[:80]})
        now = int(time.time())
        ann = {"headline": " ".join((headline or "").split())[:60] or "New on NEXUS", "items": clean,
               "published": now, "expires": now + int(days) * 86400, "by": self._current_client()}
        self.viewers.set_shared("announcement", ann)
        return {"ok": True, "count": len(clean), "headline": ann["headline"],
                "expires": time.strftime("%Y-%m-%d %H:%M", time.localtime(ann["expires"]))}

    def clear_announcement(self):
        self.viewers.set_shared("announcement", None)
        return {"ok": True}

    def get_retro_guide(self, hours=12, guide="retro"):
        key = PICK_KEYS.get(guide)
        if not self.guide or not key:
            raise ValueError(f"guide '{guide}' isn't available on this CDN (use 'trailers', 'nexustv' or 'retro')")
        picks = (self.viewers.shared(key) or {}).get("picks", {})
        out = []
        for ch in self.guide(hours, guide):
            p = picks.get(ch["channel"])
            out.append(dict(ch, currentPick={"title": p["title"], "start": p["start"], "reason": p["reason"]}
                            if p and p["end"] > time.time() else None))
        return {"guide": guide, "hours": hours, "now": int(time.time()), "channels": out}

    def publish_retro_picks(self, picks, guide="retro"):
        key = PICK_KEYS.get(guide)
        if not self.guide or not key:
            raise ValueError(f"guide '{guide}' isn't available on this CDN (use 'trailers', 'nexustv' or 'retro')")
        which = guide
        guide = {c["channel"]: c for c in self.guide(24, which)}
        out, errors = {}, []
        for p in picks:
            ch = guide.get(p.get("channel"))
            prog = next((x for x in (ch or {}).get("programmes", []) if x["start"] == p.get("start")), None)
            if not prog:
                errors.append(f"{p.get('channel')} @ {p.get('start')}")
                continue
            out[ch["channel"]] = {"title": prog["title"], "show": prog.get("show", ""), "start": prog["start"],
                                  "end": prog["end"], "reason": " ".join(str(p.get("reason", "")).split())[:80]}
        if errors:
            raise ValueError("no programme starts at: " + "; ".join(errors) +
                             f" — use channel ids and start times from get_retro_guide(guide='{which}')")
        self.viewers.set_shared(key, {"picks": out, "published": int(time.time()), "by": self._current_client()})
        return {"ok": True, "guide": which, "channels": len(out)}

    def clear_recommendations(self, viewer):
        self._viewer(viewer)
        self.viewers.set_recs(viewer, None)
        return {"ok": True, "viewer": viewer}

    # ------------------------------------------------------------------ prompts
    def _prompt(self, name, args):
        if name == "daily_refresh":
            text = ("Run the daily NEXUS refresh. 1) For every viewer from list_viewers: read the profile (history, "
                    "thumbs, My List, parental limit), choose 4-8 titles, and publish_recommendations with short reasons. "
                    "2) Call list_new_titles(days=7); if anything new hasn't been announced, publish_announcement with a "
                    "catchy headline and a blurb per title (under 60 characters); if nothing is new, leave the current "
                    "one. 3) Call get_retro_guide(hours=12, guide=\"trailers\") and publish_retro_picks(guide=\"trailers\") with "
                    "one standout trailer per Trailer+ channel, starting in the next few hours, each with a reason under "
                    "60 characters. "
                    "4) Call get_retro_guide(hours=12, guide=\"nexustv\") and publish_retro_picks(guide=\"nexustv\") "
                    "with one standout programme per Nexus TV channel, the same way. "
                    "Finish with a short summary of what changed.")
            return {"description": PROMPTS[1]["description"], "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}
        if name != "refresh_recommendations":
            raise KeyError(name)
        who = (args or {}).get("viewer") or ""
        target = f"viewer '{who}'" if who else "every viewer returned by list_viewers"
        text = (f"Refresh the NEXUS 'Recommended for you' row for {target}. For each viewer: read their profile, "
                "look through the catalogue, choose 4-8 titles (resume anything in progress first, match their tastes, "
                "skip what they finished or abandoned, add one discovery pick), write a short specific reason for each "
                "(under 60 characters), give the row a headline (" + HEADLINE_RULE + "), and publish it. "
                "Finish with a one-line summary per viewer.")
        return {"description": PROMPTS[0]["description"], "messages": [{"role": "user", "content": {"type": "text", "text": text}}]}

    # ------------------------------------------------------------------ JSON-RPC
    _tls = threading.local()

    def _current_client(self):
        return getattr(self._tls, "client", "") or "MCP client"

    def handle(self, msg, session=""):
        """Handle one JSON-RPC message (or batch). Returns (response or None, new_session_id or None)."""
        if isinstance(msg, list):
            out = [r for r in (self.handle(m, session)[0] for m in msg) if r is not None]
            return (out or None), None
        if not isinstance(msg, dict):
            return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request"}}, None
        mid, method, params = msg.get("id"), msg.get("method", ""), msg.get("params") or {}
        info = self.clients.get(session) or {}
        self._tls.client = info.get("name", "")
        if mid is None:                     # notification
            return None, None

        def ok(result):
            return {"jsonrpc": "2.0", "id": mid, "result": result}

        def err(code, text):
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": text}}

        if method == "initialize":
            ci = params.get("clientInfo") or {}
            sid = os.urandom(12).hex()
            with self.lock:
                self.clients[sid] = {"name": f"{ci.get('name', 'client')} {ci.get('version', '')}".strip(),
                                     "since": int(time.time())}
                if len(self.clients) > 50:
                    self.clients.pop(next(iter(self.clients)))
            want = params.get("protocolVersion")
            return ok({"protocolVersion": want if want in SUPPORTED else PROTOCOL, "serverInfo": SERVER_INFO,
                       "instructions": INSTRUCTIONS,
                       "capabilities": {"tools": {"listChanged": False}, "prompts": {"listChanged": False}}}), sid
        if method == "ping":
            return ok({}), None
        if method == "tools/list":
            return ok({"tools": TOOLS}), None
        if method == "prompts/list":
            return ok({"prompts": PROMPTS}), None
        if method == "prompts/get":
            try:
                return ok(self._prompt(params.get("name", ""), params.get("arguments"))), None
            except KeyError:
                return err(-32602, f"unknown prompt '{params.get('name')}'"), None
        if method == "tools/call":
            name, args = params.get("name", ""), params.get("arguments") or {}
            fn = getattr(self, name, None) if name in {t["name"] for t in TOOLS} else None
            if not fn:
                return err(-32602, f"unknown tool '{name}'"), None
            t0 = time.time()
            try:
                data, is_err = fn(**args), False
            except (TypeError, ValueError, KeyError) as e:
                data, is_err = {"error": str(e)}, True
            with self.lock:
                self.log.append({"t": int(t0), "client": self._current_client(), "tool": name, "args": args,
                                 "ok": not is_err, "error": data.get("error", "") if is_err else "",
                                 "ms": int((time.time() - t0) * 1000)})
                del self.log[:-200]
            return ok({"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}],
                       "structuredContent": data, "isError": is_err}), None
        return err(-32601, f"method not found: {method}"), None
