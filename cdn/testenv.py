"""Test Environment: drives NEXUS-TestApp (./build.sh --test) through the four ways a Roku app ends up back
on the Home screen, and records what happened.

    1  BrightScript runtime error      2  out of memory
    3  blocked screen (watchdog)       4  playback failure that nothing handles

How a run works
  * The TestApp's TestAgent sends POST /api/test/beat every second (launch id, uptime, run id, phase, note,
    memory). The answer carries a test plan when one is armed for that device.
  * The agent reports "starting", waits 1.5 s so that beat reaches the CDN, then causes the fault ("fault").
  * The CDN watches the beats: when they stop it asks the device's ECP which app is on screen, which tells
    "quit to Home" apart from "frozen". If they come back it records how long the screen was gone.
  * While a run is open the CDN keeps the device's debug console (port 8085) open and writes everything to
    data/testlogs/<run id>.log, together with its own timeline and, on a Roku, the memory figures that
    devperf reads from the developer ECP. When the app stops in the BrightScript debugger, the CDN can type
    "bt" and "var" (backtrace and variables) and then "exit", so the app goes back to Home as it would for
    a viewer.

Nothing here runs unless NEXUS-TestApp is installed; the normal builds don't have the agent.
The /api/test/* fault endpoints (slow, image, bigjson, missing, corrupt) only serve the TestApp's faults.
"""
import json
import os
import random
import re
import socket
import struct
import threading
import time
import urllib.request
import zlib

QUIT_GAP = 6          # seconds without a beat before the CDN decides the app stopped
DELIVER_WAIT = 90     # an armed run nobody picks up is closed after this
KEEP_RUNS = 60

CAUSES = [
    {"id": 1, "key": "error", "name": "BrightScript runtime error",
     "summary": "Code fails while running: using something that doesn't exist, a type mismatch, a runaway "
                "recursion, or a late result applied to a screen that has gone. Roku ends the app.",
     "logs": {
         "simulator": ["The CDN records the simulator's debug console (port 8085) for every run: open the run's log below.",
                       "By hand: telnet <Mac IP> 8085 while the TestApp runs, or the simulator's own console "
                       "(View › Toggle Developer Tools › Console).",
                       "Look for the BrightScript error line (e.g. 'Dot Operator attempted with invalid', "
                       "'Type Mismatch', 'Stack overflow') and the file and line under it."],
         "player": ["The CDN records the Roku's debug console (port 8085) for every run: open the run's log below. "
                    "With 'back to Home' ticked it also records the backtrace (bt) and variables (var), then types exit.",
                    "By hand: telnet 192.168.1.204 8085 before you start the run (one console client at a time: "
                    "close yours if the CDN's log stays empty).",
                    "Look for '-- crash' / 'BrightScript Micro Debugger', the error line, then the backtrace."]}},
    {"id": 2, "key": "memory", "name": "Out of memory",
     "summary": "The app's memory (textures, nodes, parsed data, video buffers) grows past the Roku's limit "
                "and the Roku closes it without an error message.",
     "logs": {
         "simulator": ["Not reproducible: the simulator has no memory limit and never closes the app. "
                       "Its memory figures in the log come only from the app's own heartbeat."],
         "player": ["The run's log has a memory line every 2 s from the Roku's developer ECP "
                    "(/query/chanperf/dev: used, limit; /query/r2d2-bitmaps: texture memory), plus the app's "
                    "own figures and low-memory warnings from its heartbeat.",
                    "By hand: open http://192.168.1.204:8060/query/chanperf/dev and "
                    "http://192.168.1.204:8060/query/r2d2-bitmaps, or telnet 192.168.1.204 8080 and type "
                    "chanperf, loaded_textures or r2d2_bitmaps.",
                    "Monitor tab › Device CPU & memory shows the same figures as a graph.",
                    "A memory kill usually leaves no BrightScript error: the beats stop and the Roku is on Home."]}},
    {"id": 3, "key": "watchdog", "name": "Blocked screen (watchdog)",
     "summary": "The render thread is kept busy (a long loop, a network call, thousands of cross-thread "
                "writes) so the screen stops responding and the Roku's watchdog ends the app.",
     "logs": {
         "simulator": ["Not reproducible as a quit: the simulator has no watchdog, so the screen freezes and then "
                       "comes back. The run's log shows how long the beats stopped."],
         "player": ["The run's timeline shows when the beats stopped and whether the Roku was on Home afterwards.",
                    "The debug console (8085) in the run's log may show the watchdog or rendezvous message; "
                    "a blocked render thread often prints nothing before the app goes.",
                    "By hand: telnet 192.168.1.204 8085, and Developer Settings › 'Rendezvous logging' "
                    "on 8080 (logrendezvous on) for the cross-thread test."]}},
    {"id": 4, "key": "video", "name": "Playback failure nobody handles",
     "summary": "The video player reports an error (missing stream, broken segments, a second decoder) and "
                "the code that handles it assumes details that aren't there, so the app crashes mid-playback.",
     "logs": {
         "simulator": ["The run's log has the debug console with the error from the video handler and the "
                       "player's last states (the agent reports each state in its beat).",
                       "The CDN's own request log (cdn.log) shows the playlist and segment requests and their 404s."],
         "player": ["As on the simulator, plus the Roku's video error in the console (errorInfo, errorStr).",
                    "Monitor tab › Wi-Fi playback shows the player's own telemetry for the title.",
                    "By hand: telnet 192.168.1.204 8085 and watch for the Video node error and the crash after it."]}},
]

SCENARIOS = [
    # 1 BrightScript runtime errors
    {"id": "err-startup", "cause": 1, "name": "Crash while starting", "stage": "startup", "sim": True, "player": True,
     "does": "Relaunches the TestApp; while it starts, it uses an empty value as if it were a screen element.",
     "expect": "The app closes during launch, before or just after the intro."},
    {"id": "err-invalid", "cause": 1, "name": "Using something that doesn't exist", "sim": True, "player": True,
     "does": "Calls a function on an empty (invalid) value.",
     "expect": "'Dot operator attempted with invalid…' and the app closes."},
    {"id": "err-type", "cause": 1, "name": "Type mismatch", "sim": True, "player": True,
     "does": "Adds a number to a text value.", "expect": "'Type Mismatch' and the app closes."},
    {"id": "err-recursion", "cause": 1, "name": "Runaway recursion", "sim": True, "player": True,
     "does": "A function that calls itself without end.", "expect": "'Stack overflow' and the app closes."},
    {"id": "err-stale", "cause": 1, "name": "Late result for a closed screen", "sim": True, "player": True,
     "does": "Starts a slow request, removes the screen it belongs to, then applies the result to it.",
     "expect": "About 1.5 s later: 'Dot operator attempted with invalid…' in the callback; the app closes."},
    # 2 memory
    {"id": "mem-textures", "cause": 2, "name": "Images at full size", "sim": False, "player": True,
     "does": "Adds two 1920×1080 images a second without a load size, so each takes ~8 MB of graphics memory.",
     "expect": "Texture memory climbs until the Roku closes the app (usually within a minute or two)."},
    {"id": "mem-nodes", "cause": 2, "name": "Node leak", "sim": False, "player": True,
     "does": "Creates 20,000 content nodes a second and never releases them.",
     "expect": "App memory climbs until the Roku closes the app."},
    {"id": "mem-json", "cause": 2, "name": "Large data kept in memory", "sim": False, "player": True,
     "params": {"mb": 24},
     "does": "Downloads and parses a large JSON file again and again, keeping every copy.",
     "expect": "App memory climbs in steps until the Roku closes the app."},
    {"id": "mem-play", "cause": 2, "name": "Images pile up during playback", "sim": False, "player": True,
     "params": {"seconds": 10, "title": "jaws"},
     "does": "Plays a title full screen, then adds full-size images behind it.",
     "expect": "Playback, then the app is closed while the video plays (video buffers + textures)."},
    # 3 watchdog
    {"id": "block-startup", "cause": 3, "name": "Blocked while starting", "stage": "startup", "sim": False, "player": True,
     "params": {"seconds": 30},
     "does": "Relaunches the TestApp and keeps its screen thread busy for the set time while it starts.",
     "expect": "The intro freezes; the Roku ends the app if it stays unresponsive too long."},
    {"id": "block-loop", "cause": 3, "name": "Busy screen thread", "sim": False, "player": True,
     "params": {"seconds": 30},
     "does": "Runs a loop on the screen (render) thread for the set time.",
     "expect": "Frozen picture, keys ignored; the watchdog ends the app."},
    {"id": "block-sync", "cause": 3, "name": "Network call on the screen thread", "sim": False, "player": True,
     "params": {"seconds": 30},
     "does": "Makes a network request directly on the screen thread to an endpoint that answers after the set time.",
     "expect": "On a Roku the request object isn't allowed on that thread, so the app errors at once; "
               "where it is allowed, the screen freezes until the answer."},
    {"id": "block-storm", "cause": 3, "name": "Cross-thread write storm", "sim": False, "player": True,
     "params": {"count": 300000, "seconds": 4},
     "does": "A background task writes to a screen node 300,000 times while the screen thread is busy.",
     "expect": "Each write waits for the screen thread (a rendezvous); the screen stalls and may be ended."},
    # 4 playback
    {"id": "vid-missing", "cause": 4, "name": "Stream not found", "sim": True, "player": True,
     "does": "Plays an HLS address that answers 404; the error handler reads details that aren't there.",
     "expect": "Video error, then the handler crashes ('Dot operator attempted with invalid…') and the app closes."},
    {"id": "vid-corrupt", "cause": 4, "name": "Broken segments", "sim": True, "player": True,
     "does": "Plays a valid HLS playlist whose segments are random bytes.",
     "expect": "The decoder fails, the error handler crashes and the app closes."},
    {"id": "vid-two", "cause": 4, "name": "Second video decoder", "sim": False, "player": True,
     "params": {"seconds": 8, "title": "jaws"},
     "does": "Plays a title, then starts a second video player on top of it.",
     "expect": "Many Rokus can't decode two streams: the second player errors and the handler crashes. "
               "The simulator plays both, so it doesn't reproduce this."},
]
BY_ID = {s["id"]: s for s in SCENARIOS}

_lock = threading.RLock()
_devices = {}        # ip -> latest beat + bookkeeping
_runs = []           # newest last
_dir = None
_is_sim = None       # callable(ip) -> bool, from server.py
_devperf = None


def init(data_dir, is_simulator, devperf_mod):
    global _dir, _is_sim, _devperf
    _dir = os.path.join(data_dir, "testlogs")
    os.makedirs(_dir, exist_ok=True)
    _is_sim = is_simulator
    _devperf = devperf_mod
    try:
        with open(os.path.join(_dir, "runs.json")) as f:
            _runs.extend(json.load(f)[-KEEP_RUNS:])
    except (OSError, ValueError):
        pass
    for r in _runs:                       # a CDN restart closes whatever was open
        if r.get("status") in ("armed", "running"):
            r["status"], r["outcome"] = "closed", r.get("outcome") or "CDN restarted during the run"
    threading.Thread(target=_watch, daemon=True).start()


def _save():
    try:
        with open(os.path.join(_dir, "runs.json"), "w") as f:
            json.dump(_runs[-KEEP_RUNS:], f, indent=1)
    except OSError:
        pass


def _log(run, text):
    line = time.strftime("%H:%M:%S") + "  " + text.rstrip("\n")
    try:
        with open(os.path.join(_dir, run["id"] + ".log"), "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


def _event(run, text):
    run.setdefault("events", []).append({"t": round(time.time(), 1), "text": text})
    _log(run, "[CDN] " + text)


# ---------------------------------------------------------------- the TestApp's heartbeat
def beat(ip, body):
    """POST /api/test/beat. Returns {"plan": {...}} when a run is waiting for this device."""
    now = time.time()
    b = {k.lower(): v for k, v in (body or {}).items()}
    with _lock:
        d = _devices.get(ip)
        fresh = d is None or d.get("launch") != b.get("launch")
        if d is None:
            d = _devices[ip] = {"ip": ip, "firstSeen": now}
        if fresh:
            d["launchedAt"] = now - (b.get("uptime") or 0) / 1000.0
        d.update({"launch": b.get("launch"), "uptime": b.get("uptime"), "run": b.get("run") or "",
                  "phase": b.get("phase") or "idle", "note": b.get("note") or "", "model": b.get("model") or "",
                  "screen": b.get("screen") or "", "mem": b.get("mem") or {}, "last": now})
        if "sim" not in d:
            d["sim"] = None
        run = _open_run(ip)
        plan = None
        if run:
            if run.get("lastBeat") and now - run["lastBeat"] > QUIT_GAP and run["status"] == "running":
                gap = now - run["lastBeat"]
                if d["launch"] == run.get("launch"):
                    _event(run, f"beats came back after {gap:.0f} s: the app was frozen, not closed")
                    run["frozen"] = max(run.get("frozen", 0), round(gap))
            if d["run"] == run["id"]:
                if run["status"] == "armed":
                    run["status"], run["startedAt"], run["launch"] = "running", now, d["launch"]
                    _event(run, f"the TestApp picked up the run (launch {d['launch']})")
                if d["phase"] != run.get("phase"):
                    run["phase"] = d["phase"]
                    _event(run, f"phase: {d['phase']}" + (f" ({d['note']})" if d["note"] else ""))
                elif d["note"] and d["note"] != run.get("note"):
                    _log(run, f"[app] {d['note']}")
                run["note"] = d["note"]
                run["lastBeat"] = now
                if d["phase"] in ("survived", "stopped"):
                    _close(run, "survived" if d["phase"] == "survived" else "stopped",
                           "the app kept running" + (f": {d['note']}" if d["note"] else ""))
            elif run["status"] == "armed":
                ok = True
                if run.get("stage") == "startup":
                    ok = d["launch"] != run.get("armLaunch") and (d.get("uptime") or 0) < 30000
                if ok:
                    plan = {k: v for k, v in run["plan"].items()}
            elif run["status"] == "running" and d["launch"] != run.get("launch"):
                _event(run, "the TestApp started again (new launch): the earlier one had closed")
                _close(run, "quit", "the app closed and was started again")
        return {"ok": True, "plan": plan}


def _open_run(ip):
    for r in reversed(_runs):
        if r["target"] == ip and r["status"] in ("armed", "running"):
            return r
    return None


def _close(run, status, outcome):
    run["status"], run["outcome"], run["endedAt"] = "done", outcome, time.time()
    run["result"] = status
    _event(run, "result: " + outcome)
    _save()


# ---------------------------------------------------------------- arming and controlling runs
def start(body):
    """POST /api/test/run {scenario, target, seconds?, title?, mb?, count?, autoExit?}"""
    sc = BY_ID.get(str(body.get("scenario") or ""))
    if not sc:
        raise ValueError("unknown scenario")
    ip = str(body.get("target") or "").strip()
    if not re.match(r"^\d{1,3}(\.\d{1,3}){3}$", ip):
        raise ValueError("choose a target device")
    with _lock:
        cur = _open_run(ip)
        if cur:
            _close(cur, "replaced", "replaced by a new run")
        d = _devices.get(ip, {})
        sim = _is_sim(ip) if _is_sim else False
        if sim and not sc["sim"]:
            raise ValueError(f"'{sc['name']}' doesn't reproduce on the simulator: run it on the Roku player")
        params = dict(sc.get("params") or {})
        for k in ("seconds", "title", "mb", "count"):
            if body.get(k) not in (None, ""):
                params[k] = body.get(k)
        rid = time.strftime("%Y%m%d-%H%M%S-") + sc["id"]
        run = {"id": rid, "scenario": sc["id"], "name": sc["name"], "cause": sc["cause"], "target": ip,
               "device": "BrightScript Simulator" if sim else (d.get("model") or "Roku"), "sim": sim,
               "stage": sc.get("stage", "now"), "armedAt": time.time(), "status": "armed",
               "armLaunch": d.get("launch"), "autoExit": body.get("autoExit", True) is not False,
               "plan": dict({"id": rid, "scenario": sc["id"], "name": sc["name"]}, **params), "params": params}
        _runs.append(run)
        del _runs[:-KEEP_RUNS]
        _event(run, f"armed '{sc['name']}' for {run['device']} ({ip})" + (f" with {params}" if params else ""))
        _save()
    threading.Thread(target=_console, args=(run,), daemon=True).start()
    if run["stage"] == "startup":
        threading.Thread(target=_relaunch_for, args=(run,), daemon=True).start()
    elif not d or time.time() - d.get("last", 0) > QUIT_GAP:
        _event(run, "the TestApp isn't sending beats from this device: open it (or press Relaunch)")
    return run


def stop(ip):
    """Ends the open run on a device and tells the agent to clean up (for tests that don't crash)."""
    with _lock:
        run = _open_run(ip)
        if run:
            _close(run, "stopped", "stopped from the Test Environment")
        sid = "stop-" + str(int(time.time()))
        rr = {"id": sid, "scenario": "stop", "name": "stop", "target": ip, "status": "armed", "stage": "now",
              "armedAt": time.time(), "plan": {"id": sid, "scenario": "stop"}, "hidden": True}
        _runs.append(rr)
    return {"ok": True}


def relaunch(ip):
    """Home, then launch the TestApp again (ECP). Works on a Roku in developer mode and on the simulator."""
    try:
        _ecp(ip, "/keypress/Home", "POST")
    except Exception:  # noqa: BLE001
        pass
    time.sleep(2.5)
    app = _app_id(ip)
    if not app:
        return {"ok": False, "error": "The TestApp isn't installed on this device"}
    try:
        _ecp(ip, f"/launch/{app}", "POST")
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"ECP launch failed: {e}"}
    for _ in range(8):                    # the simulator accepts the launch but doesn't start the app
        time.sleep(1)
        if "NEXUS" in (_active_app(ip) or ""):
            return {"ok": True, "app": app}
    if _is_sim and _is_sim(ip):
        return {"ok": False, "error": "The simulator doesn't start apps over ECP: reopen NEXUS-TestApp.zip "
                                      "(File › Open Recent) and the armed test runs as it starts"}
    return {"ok": False, "error": "The Roku didn't open the TestApp: start it from the Roku's Home screen"}


def _relaunch_for(run):
    r = relaunch(run["target"])
    with _lock:
        _event(run, "relaunched the TestApp for a start-up test" if r.get("ok")
               else "couldn't relaunch the TestApp (" + r.get("error", "") + "): start it by hand")


def _ecp(ip, path, method="GET", timeout=3):
    req = urllib.request.Request(f"http://{ip}:8060{path}", data=b"" if method == "POST" else None, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def _app_id(ip):
    try:
        xml = _ecp(ip, "/query/apps")
    except Exception:  # noqa: BLE001
        return None
    if 'id="dev"' in xml:
        return "dev"
    m = re.search(r'<app id="([^"]+)"[^>]*>NEXUS[^<]*</app>', xml)
    return m.group(1) if m else None


def _active_app(ip):
    try:
        xml = _ecp(ip, "/query/active-app")
    except Exception:  # noqa: BLE001
        return None
    m = re.search(r"<app[^>]*>([^<]*)</app>", xml)
    return m.group(1).strip() if m else "?"


# ---------------------------------------------------------------- watching runs
def _watch():
    while True:
        time.sleep(1)
        now = time.time()
        with _lock:
            runs = [r for r in _runs if r["status"] in ("armed", "running") and not r.get("hidden")]
            for r in [r for r in _runs if r.get("hidden") and r["status"] == "armed" and now - r["armedAt"] > 15]:
                r["status"] = "done"
        for r in runs:
            if r["status"] == "armed" and now - r["armedAt"] > DELIVER_WAIT:
                with _lock:
                    _close(r, "not-started", "the TestApp never picked up the run (was it open on that device?)")
                continue
            if r["status"] != "running":
                continue
            gap = now - (r.get("lastBeat") or r["startedAt"])
            if gap > QUIT_GAP and not r.get("gapChecked"):
                r["gapChecked"] = True
                app = _active_app(r["target"])
                with _lock:
                    _event(r, f"no beat for {gap:.0f} s; app on screen now: {app or 'no ECP answer'}")
                    if app is not None and "NEXUS" not in app:
                        _close(r, "quit", "quit to Home" + (" (the debugger was exited by the CDN)" if r.get("exited") else ""))
                    else:
                        r["outcome"] = "frozen: still on screen without beats"
            elif gap <= QUIT_GAP and r.get("gapChecked"):
                r["gapChecked"] = False
            if r["status"] == "running" and r.get("gapChecked") and gap > 45:
                with _lock:
                    app = _active_app(r["target"])
                    if app is not None and "NEXUS" not in app:
                        _close(r, "quit", "quit to Home after freezing for a while")
                    elif gap > 120:
                        _close(r, "frozen", "frozen: no beats for 2 minutes and still on screen (or stopped in the debugger)")
            if r["status"] == "running" and not r["sim"] and int(now) % 2 == 0 and _devperf:
                lt = _devperf.latest(r["target"])
                s = (lt or {}).get("sample")
                if s:
                    with _lock:
                        _log(r, "[mem] " + ", ".join(f"{k} {v}" for k, v in s.items() if k != "t"))
                        r["peakMem"] = (lt or {}).get("peak")


# ---------------------------------------------------------------- debug console capture (port 8085)
def _console(run):
    ip = run["target"]
    try:
        s = socket.create_connection((ip, 8085), timeout=4)
    except OSError as e:
        with _lock:
            _event(run, f"couldn't open the debug console {ip}:8085 ({e}); is another telnet client attached?")
        return
    with _lock:
        _event(run, f"recording the debug console {ip}:8085")
    s.settimeout(0.3)
    skipped, until = 0, time.time() + 0.8          # the console replays its history on connect: skip it
    while time.time() < until:
        try:
            data = s.recv(65536)
            if not data:
                break
            skipped += len(data)
        except socket.timeout:
            pass
    if skipped:
        _log(run, f"[console] (connected; {skipped} bytes of earlier console history skipped)")
    s.settimeout(1.0)
    buf, done_at, sent = "", None, False
    try:
        while True:
            try:
                data = s.recv(4096)
                if not data:
                    break
                txt = data.decode("utf-8", "replace")
                buf += txt
                for line in txt.replace("\r", "").split("\n"):
                    if line.strip():
                        _log(run, "[console] " + line)
                if run.get("autoExit") and not sent and re.search(r"Debugger>|Micro Debugger", buf):
                    sent = True
                    time.sleep(0.5)
                    for cmd in ("bt", "var"):
                        s.sendall((cmd + "\r\n").encode())
                        time.sleep(1.2)
                    s.sendall(b"exit\r\n")
                    run["exited"] = True
                    with _lock:
                        _event(run, "the app stopped in the debugger: recorded bt and var, then typed exit")
                buf = buf[-2000:]
            except socket.timeout:
                pass
            if run["status"] not in ("armed", "running"):
                done_at = done_at or time.time()
                if time.time() - done_at > 8:
                    break
    finally:
        s.close()


# ---------------------------------------------------------------- what the admin page shows
def state():
    now = time.time()
    with _lock:
        devs = []
        for d in sorted(_devices.values(), key=lambda x: -x["last"]):
            if now - d["last"] > 3600:
                continue
            if d.get("sim") is None and _is_sim:
                d["sim"] = _is_sim(d["ip"])
            devs.append({**{k: d.get(k) for k in ("ip", "model", "phase", "note", "screen", "mem", "run", "sim")},
                         "online": now - d["last"] <= QUIT_GAP, "ago": round(now - d["last"]),
                         "uptime": round((d.get("uptime") or 0) / 1000)})
        runs = [{k: v for k, v in r.items() if k not in ("plan",)} for r in reversed(_runs) if not r.get("hidden")]
    return {"causes": CAUSES, "scenarios": SCENARIOS, "devices": devs, "runs": runs}


def log_text(rid):
    if not re.match(r"^[\w.-]+$", rid or ""):
        return None
    try:
        with open(os.path.join(_dir, rid + ".log"), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return None


def clear():
    with _lock:
        keep = [r for r in _runs if r["status"] in ("armed", "running")]
        for r in _runs:
            if r not in keep:
                try:
                    os.remove(os.path.join(_dir, r["id"] + ".log"))
                except OSError:
                    pass
        _runs[:] = keep
        _save()


# ---------------------------------------------------------------- fault endpoints for the TestApp
_png_cache = {}
_json_cache = {}


def png(w, h, n):
    """A plain-colour PNG of w×h (decoded it takes w*h*4 bytes of texture memory whatever its file size)."""
    w, h = max(16, min(int(w), 3840)), max(16, min(int(h), 2160))
    key = (w, h, n % 12)
    if key not in _png_cache:
        hue = [(180, 85, 60), (70, 99, 127), (200, 164, 92), (122, 122, 82)][n % 4]
        shade = 0.6 + 0.1 * ((n // 4) % 4)
        px = bytes(int(c * shade) for c in hue)
        row = b"\x00" + px * w
        raw = zlib.compress(row * h, 6)

        def chunk(t, data):
            return struct.pack(">I", len(data)) + t + data + struct.pack(">I", zlib.crc32(t + data) & 0xFFFFFFFF)
        _png_cache[key] = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                           + chunk(b"IDAT", raw) + chunk(b"IEND", b""))
    return _png_cache[key]


def bigjson(mb):
    mb = max(1, min(int(mb), 64))
    if mb not in _json_cache:
        rnd = random.Random(mb)
        items, size = [], 0
        while size < mb * 1048576:
            it = {"id": len(items), "title": "Item %d" % len(items), "tags": ["a", "b", "c"],
                  "text": "".join(rnd.choice("abcdefghij ") for _ in range(180))}
            items.append(it)
            size += 260
        _json_cache[mb] = json.dumps({"items": items}).encode()
    return _json_cache[mb]


def corrupt_playlist():
    lines = ["#EXTM3U", "#EXT-X-VERSION:3", "#EXT-X-TARGETDURATION:4", "#EXT-X-MEDIA-SEQUENCE:0"]
    for i in range(6):
        lines += ["#EXTINF:4.0,", f"corrupt/seg{i}.ts"]
    lines.append("#EXT-X-ENDLIST")
    return "\n".join(lines) + "\n"


def corrupt_segment(i):
    return random.Random(i).randbytes(188 * 400)
