"""Adaptive streaming: every local video also becomes an HLS ladder (1080p / 720p / 480p / 360p).

A single MP4 at one bit rate stalls when the Wi-Fi drops below that rate. Each upload (and every
catalogue video already on disk, at CDN start) is converted in the background by
tools/hls_ladder.swift into media/hls/<key>/:

    master.m3u8                 one #EXT-X-STREAM-INF line per quality level
    1080p/index.m3u8 init.mp4 seg00001.m4s ...   (fMP4 segments, 6 s each, H.264 + stereo AAC)
    720p/... 480p/... 360p/...
    meta.json                   source size/mtime + the levels made

Roku and the BrightScript simulator (hls.js) measure throughput while they play and move between
levels on their own. All levels are H.264 + AAC, so HEVC or Dolby-audio sources also play in the
simulator. Until a title's ladder is ready, the app gets the original file as before.

MP4/MOV/M4V are read by AVFoundation. MKV (which AVFoundation can't open) has its video packets
indexed by mkv.packets() and decoded by VideoToolbox; its audio is pulled out as an elementary
stream (Dolby is turned into AAC with compat's dolby2aac first).
"""
import hashlib
import json
import mmap
import os
import re
import shutil
import struct
import subprocess
import tempfile
import threading
import time

import compat
import mkv

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MEDIA_DIR = os.path.join(HERE, "media")
HLS_DIR = os.path.join(MEDIA_DIR, "hls")
TOOL_SRC = os.path.join(ROOT, "tools", "hls_ladder.swift")
TOOL = os.path.join(ROOT, "tools", "build", "hls_ladder")
LADDER = [1080, 720, 480, 360]
VERSION = 2          # 2: audio as its own rendition (Roku plays no sound from muxed fMP4)

_lock = threading.Lock()
_queue = []                 # source paths waiting, front = next
_state = {}                 # path -> {"state", "progress", "error"}
_wake = threading.Event()
_worker = None
enabled = True


def key_for(full):
    base = re.sub(r"[^A-Za-z0-9_-]+", "-", os.path.splitext(os.path.basename(full))[0]).strip("-")[:48] or "video"
    # the ladder version is part of the folder (= URL), so players never mix cached segments of an old layout
    return f"{base}-{hashlib.sha1(full.encode()).hexdigest()[:8]}-v{VERSION}"


def _dir(full):
    return os.path.join(HLS_DIR, key_for(full))


def _sig(full):
    st = os.stat(full)
    return {"size": st.st_size, "mtime": int(st.st_mtime), "version": VERSION}


def ready(full):
    """meta dict if a current ladder exists for this source, else None."""
    if not full:
        return None
    try:
        with open(os.path.join(_dir(full), "meta.json")) as f:
            meta = json.load(f)
        if meta.get("source") == _sig(full) and os.path.isfile(os.path.join(_dir(full), "master.m3u8")):
            return meta
    except (OSError, ValueError):
        pass
    return None


def master_rel(full):
    """'media/hls/<key>/master.m3u8' for a ready ladder, else None."""
    return f"media/hls/{key_for(full)}/master.m3u8" if ready(full) else None


def status(full):
    meta = ready(full)
    if meta:
        return {"state": "done", "progress": 1, "renditions": meta.get("renditions", []), "master": master_rel(full)}
    with _lock:
        st = dict(_state.get(full) or {"state": "none", "progress": 0})
        if full in _queue:
            st.update(state="queued", position=_queue.index(full) + 1)
    return st


def ensure(full, urgent=False):
    """Queue `full` for conversion (urgent = next in line, e.g. someone just pressed play)."""
    if not enabled or not full or not os.path.isfile(full) or full.endswith(".sim.mkv"):
        return
    if not full.lower().endswith((".mp4", ".m4v", ".mov", ".mkv")) or ready(full):
        return
    with _lock:
        cur = _state.get(full, {}).get("state")
        if cur == "running" or (cur == "error" and not urgent):
            return
        if full in _queue:
            if not urgent:
                return
            _queue.remove(full)
        _queue.insert(0, full) if urgent else _queue.append(full)
        _start_worker()
    _wake.set()


def warm(paths):
    for p in paths:
        ensure(p)


def overview():
    with _lock:
        running = [dict(v, path=os.path.relpath(k, HERE)) for k, v in _state.items() if v.get("state") == "running"]
        return {"enabled": enabled, "ladder": LADDER, "queued": [os.path.relpath(p, HERE) for p in _queue], "running": running,
                "errors": {os.path.relpath(k, HERE): v.get("error") for k, v in _state.items() if v.get("state") == "error"}}


# ------------------------------------------------------------------ worker
def _start_worker():
    global _worker
    if _worker and _worker.is_alive():
        return
    _worker = threading.Thread(target=_run, name="hls-ladder", daemon=True)
    _worker.start()


def _run():
    while True:
        with _lock:
            full = _queue.pop(0) if _queue else None
            if full:
                _state[full] = {"state": "running", "progress": 0, "started": time.time()}
        if not full:
            _wake.wait(30)
            _wake.clear()
            continue
        if ready(full) or not os.path.isfile(full):
            with _lock:
                _state.pop(full, None)
            continue
        t = time.time()
        try:
            meta = _build(full)
            with _lock:
                _state[full] = {"state": "done", "progress": 1}
            levels = ", ".join(f"{r['height']}p" for r in meta["renditions"])
            print(f"[hls] {os.path.basename(full)}: {levels} in {time.time() - t:.0f}s", flush=True)
        except Exception as e:  # noqa: BLE001
            with _lock:
                _state[full] = {"state": "error", "progress": 0, "error": str(e)[:300]}
            print(f"[hls] {os.path.basename(full)}: failed: {e}", flush=True)


def _tool():
    if not os.path.exists(TOOL) or os.path.getmtime(TOOL) < os.path.getmtime(TOOL_SRC):
        os.makedirs(os.path.dirname(TOOL), exist_ok=True)
        r = subprocess.run(["swiftc", "-O", TOOL_SRC, "-o", TOOL], capture_output=True, text=True, timeout=900)
        if r.returncode:
            raise RuntimeError("could not build hls_ladder: " + r.stderr.strip()[-300:])
    return TOOL


def _adts_from_asc(asc):
    asc = asc or b"\x12\x10"
    return (asc[0] >> 3), ((asc[0] & 7) << 1) | (asc[1] >> 7), (asc[1] >> 3) & 15


def _audio_es(read, codec, private, pkts, work):
    """Write an audio elementary stream AVFoundation can open (or None if the codec isn't supported)."""
    if not pkts:
        return None
    if codec in ("A_AAC", "mp4a") or codec.startswith("A_AAC"):
        prof, ri, ch = _adts_from_asc(private)
        es = os.path.join(work, "audio.aac")
        with open(es, "wb") as o:
            for p in pkts:
                o.write(compat._adts(ri, ch, prof, read(p[0], p[1])))
        return es
    if codec.startswith(compat.DOLBY_MKV) or codec in compat.DOLBY_MP4:
        es = os.path.join(work, "audio.ec3" if codec in ("A_EAC3", "ec-3") else "audio.ac3")
        with open(es, "wb") as o:
            for p in pkts:
                o.write(read(p[0], p[1]))
        m4a = os.path.join(work, "audio.m4a")
        compat._decode_to_aac(es, m4a)
        return m4a
    if codec in ("A_MPEG/L3", ".mp3"):
        es = os.path.join(work, "audio.mp3")
        with open(es, "wb") as o:
            for p in pkts:
                o.write(read(p[0], p[1]))
        return es
    return None


def _build(full):
    tool = _tool()
    out = _dir(full)
    tmp = out + ".part"
    shutil.rmtree(tmp, ignore_errors=True)
    os.makedirs(tmp)
    work = tempfile.mkdtemp(prefix="nexus-hls-")
    rungs = ",".join(str(h) for h in LADDER)
    try:
        with open(full, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as mm:
            read = lambda pos, size: bytes(mm[pos:pos + size])
            if full.lower().endswith(".mkv"):
                info = mkv.probe(full)
                vt = next((t for t in info["tracks"] if t["type"] == "video"), None)
                if not vt or vt["codec"] not in ("V_MPEG4/ISO/AVC", "V_MPEGH/ISO/HEVC"):
                    raise RuntimeError(f"video codec {vt and vt['codec']} can't be converted")
                auds = [t for t in info["tracks"] if t["type"] == "audio"]
                usable = [a for a in auds if a["codec"].startswith(("A_AAC", "A_AC3", "A_EAC3", "A_MPEG/L3"))]
                at = compat.choose_audio(usable) if usable else None
                tracks, _, pk = mkv.packets(full, [vt["number"]] + ([at["number"]] if at else []))
                vpk = pk[vt["number"]]
                if not vpk:
                    raise RuntimeError("no video packets")
                v0 = min(p[2] for p in vpk)
                job = os.path.join(work, "job.bin")
                with open(job, "wb") as o:
                    codec = b"hvc1" if "HEVC" in vt["codec"] else b"avc1"
                    priv = tracks[vt["number"]].get("_private") or b""
                    path = full.encode()
                    o.write(b"NXHL" + codec + struct.pack(">II", vt.get("width") or 1920, vt.get("height") or 1080))
                    o.write(struct.pack(">I", len(priv)) + priv + struct.pack(">I", len(path)) + path)
                    o.write(struct.pack(">I", len(vpk)))
                    for pos, size, t_ms, _ in vpk:
                        o.write(struct.pack(">QIq", pos, size, int(round(t_ms * 1000))))
                cmd = [tool, "mkv", job, tmp, rungs]
                if at:
                    apk = pk[at["number"]]
                    es = _audio_es(read, at["codec"], tracks[at["number"]].get("_private"), apk, work)
                    if es:
                        cmd += [es, str(round(apk[0][2] - v0, 3))]
            else:
                trs = compat.mp4_tracks(mm)
                vt = next((t for t in trs if t["kind"] == "vide"), None)
                auds = [t for t in trs if t["kind"] == "soun"]
                cmd = [tool, "asset", full, tmp, rungs]
                if vt and auds and not any(a.get("fourcc") in ("mp4a", ".mp3") for a in auds):
                    # Dolby-only MP4: AVFoundation can't decode plain AC3, so make AAC first
                    at = auds[0]
                    es = _audio_es(read, at.get("fourcc", ""), at.get("private"), at["samples"], work)
                    if es:
                        vshift = min((s[2] for s in vt["samples"]), default=0)
                        cmd += [es, str(round(max(0.0, at["samples"][0][2] - vshift), 3))]
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        last = ""
        for line in proc.stdout:
            line = line.strip()
            if line.startswith("progress "):
                with _lock:
                    if full in _state:
                        _state[full]["progress"] = float(line.split()[1])
            elif line:
                last = line
        err = proc.stderr.read()
        proc.wait()
        try:
            res = json.loads(last)
        except ValueError:
            res = {"ok": False, "error": (err or last or "hls_ladder failed").strip()[-300:]}
        if not res.get("ok"):
            raise RuntimeError(res.get("error") or "hls_ladder failed")
        meta = {"source": _sig(full), "renditions": res["renditions"], "duration": res.get("duration"),
                "fps": res.get("fps"), "audio": res.get("audio"), "made": int(time.time())}
        with open(os.path.join(tmp, "meta.json"), "w") as f:
            json.dump(meta, f, indent=1)
        shutil.rmtree(out, ignore_errors=True)
        os.rename(tmp, out)
        stem = os.path.basename(out).rsplit("-v", 1)[0]
        for old in os.listdir(HLS_DIR):              # ladders of earlier versions of this source
            if old != os.path.basename(out) and (old == stem or old.startswith(stem + "-v")) and not old.endswith(".part"):
                shutil.rmtree(os.path.join(HLS_DIR, old), ignore_errors=True)
        return meta
    finally:
        shutil.rmtree(work, ignore_errors=True)
        shutil.rmtree(tmp, ignore_errors=True)
