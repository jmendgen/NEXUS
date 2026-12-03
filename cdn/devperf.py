"""Device CPU and memory for the Monitor tab and the TV's stats for nerds.

Two sources:
  * the app's own heartbeat (POST /api/device/heartbeat every 5 s): roAppMemoryMonitor's view of its
    memory, the device model and the screen being shown;
  * the Roku's developer ECP on port 8060, polled by the CDN while a device is sending heartbeats:
      /query/chanperf/dev   CPU % (user/sys over the last second) and memory (res, anon, file, shared,
                            swap, limit), every second
      /query/r2d2-bitmaps   texture (graphics) memory and the largest bitmaps, every 5 s
    These only answer while NEXUS is the app on screen and the Roku is in developer mode; the
    BrightScript Simulator has no such endpoints, so its card shows the heartbeat figures only.

History is kept in memory only (10 minutes per device at 1 s), never in db.json.
"""
import collections
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET

POLL = 1.0            # chanperf interval (s)
TEX_EVERY = 5         # r2d2-bitmaps every n polls
ACTIVE_FOR = 15       # a device is polled while its last heartbeat is younger than this (s)
KEEP = 600            # samples kept per device
PORT = 8060

_APP_KEYS = {k.lower(): k for k in ("limitPercent", "availableKB", "maxForegroundMemory", "maxBackgroundMemory",
                                     "maxRokuManagedHeapMemory", "warning")}
_lock = threading.Lock()
_dev = {}             # ip -> state
_thread = None


def _get(ip, path, timeout=2.0):
    with urllib.request.urlopen(f"http://{ip}:{PORT}{path}", timeout=timeout) as r:
        return ET.fromstring(r.read())


def _f(el, path, cast=float, default=0):
    x = el.find(path)
    try:
        return cast(x.text) if x is not None and x.text is not None else default
    except ValueError:
        return default


def _new(ip):
    return {"ip": ip, "hb": {}, "lastHb": 0, "state": "waiting", "note": "", "samples": collections.deque(maxlen=KEEP),
            "tex": None, "bitmaps": [], "fails": 0, "nextTry": 0, "polls": 0, "peak": {}}


def heartbeat(ip, body):
    """Called for every app heartbeat (and player telemetry): marks the device active."""
    with _lock:
        d = _dev.setdefault(ip, _new(ip))
        hb = {k: body.get(k) for k in ("viewer", "name", "model", "modelName", "os", "screen", "app", "version") if body.get(k) is not None}
        if isinstance(hb.get("app"), dict):             # BrightScript lower-cases keys set with dot notation
            hb["app"] = {_APP_KEYS.get(k.lower(), k): v for k, v in hb["app"].items()}
        d["hb"].update(hb)
        d["lastHb"] = time.time()
    _ensure_thread()


def _chanperf(ip):
    root = _get(ip, "/query/chanperf/dev")
    if (root.findtext("status") or "") != "OK":
        return None, (root.findtext("error") or "no data").strip()
    p = root.find("plugin")
    user, sys_ = _f(p, "cpu-percent/user"), _f(p, "cpu-percent/sys")
    mem = {k: _f(p, f"memory/{k}", int) for k in ("used", "res", "anon", "file", "shared", "swap", "limit")}
    return {"t": round(time.time(), 1), "user": user, "sys": sys_, "cpu": round(user + sys_, 1), **mem}, ""


def _textures(ip):
    root = _get(ip, "/query/r2d2-bitmaps", timeout=4.0)
    if (root.findtext("status") or "OK") == "FAILED":
        return None, []
    best, bitmaps = None, []
    for g in root.iter("rographics"):
        used = _f(g, "texture-memory/used", int)
        if best is None or used > best["used"]:
            best = {"used": used, "max": _f(g, "texture-memory/max", int), "available": _f(g, "texture-memory/available", int),
                    "system": _f(g, "sytem-memory/used", int)}      # (sic: the Roku spells it "sytem")
            bitmaps = [{"name": b.findtext("name") or "?", "w": _f(b, "width", int), "h": _f(b, "height", int),
                        "size": _f(b, "size", int)} for b in g.iter("bitmap")]
    bitmaps.sort(key=lambda b: -b["size"])
    if best is not None:
        best["count"] = len(bitmaps)
    return best, bitmaps[:8]


def _poll(ip, d):
    now = time.time()
    if now < d["nextTry"]:
        return
    try:
        s, err = _chanperf(ip)
    except Exception as e:  # noqa: BLE001  (no ECP: simulator, dev mode off, device asleep)
        d["fails"] += 1
        d["state"], d["note"] = "unavailable", f"no developer ECP on {ip}:{PORT} ({e.__class__.__name__})"
        d["nextTry"] = now + min(30, 2 * d["fails"])          # back off: the simulator never answers
        return
    d["fails"] = 0
    if s is None:                                           # another app on screen, or NEXUS starting
        d["state"], d["note"] = "inactive", err
        d["nextTry"] = now + 3
        return
    d["polls"] += 1
    if d["polls"] % TEX_EVERY == 1 or d["tex"] is None:
        try:
            d["tex"], d["bitmaps"] = _textures(ip)
        except Exception:  # noqa: BLE001
            pass
    if d["tex"]:
        s["tex"], s["texMax"] = d["tex"]["used"], d["tex"]["max"]
    d["samples"].append(s)
    for k in ("cpu", "used", "tex"):
        if k in s and s[k] > d["peak"].get(k, 0):
            d["peak"][k] = s[k]
    d["state"], d["note"] = "ok", ""


def _loop():
    while True:
        t0 = time.time()
        with _lock:
            todo = [(ip, d) for ip, d in _dev.items() if t0 - d["lastHb"] < ACTIVE_FOR]
            for ip, d in _dev.items():
                if t0 - d["lastHb"] >= ACTIVE_FOR:
                    d["state"], d["note"] = "idle", "app not running (no heartbeat)"
        for ip, d in todo:                                  # ECP calls outside the lock
            _poll(ip, d)
        time.sleep(max(0.05, POLL - (time.time() - t0)))


def _ensure_thread():
    global _thread
    if _thread is None or not _thread.is_alive():
        _thread = threading.Thread(target=_loop, name="devperf", daemon=True)
        _thread.start()


def latest(ip):
    """Newest figures for one device (stats for nerds on the TV)."""
    with _lock:
        d = _dev.get(ip)
        if not d:
            return None
        s = d["samples"][-1] if d["samples"] and d["state"] == "ok" else None
        return {"state": d["state"], "note": d["note"], "sample": s, "tex": d["tex"] if s else None,
                "peak": dict(d["peak"]), "app": d["hb"].get("app")}


def snapshot(points=300):
    """Every device seen in the last hour with its history (Monitor tab)."""
    now, out = time.time(), []
    with _lock:
        for ip, d in _dev.items():
            if now - d["lastHb"] > 3600:
                continue
            hist = list(d["samples"])[-points:]
            out.append({"ip": ip, **d["hb"], "state": d["state"], "note": d["note"], "lastHb": int(d["lastHb"]),
                        "latest": hist[-1] if hist else None, "history": hist, "tex": d["tex"],
                        "bitmaps": d["bitmaps"], "peak": dict(d["peak"])})
    out.sort(key=lambda x: -x["lastHb"])
    return out
