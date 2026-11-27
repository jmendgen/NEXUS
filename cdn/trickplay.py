"""Scrubbing thumbnails ("trick play") for local titles and episodes.

One small JPEG every INTERVAL seconds, made once per video in the background by
tools/trickplay.swift and kept in data/trick/<key>/NNNNN.jpg, where NNNNN = time / INTERVAL.
MP4/MOV files are read by AVFoundation; MKV files (which AVFoundation can't open) have their
keyframes located by mkv.packets() and decoded by VideoToolbox.
"""
import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
import threading

import mkv

INTERVAL = 10
WIDTH = 320
ROOT = os.path.dirname(os.path.abspath(__file__))
TRICK_DIR = os.path.join(ROOT, "data", "trick")
TOOL_SRC = os.path.join(os.path.dirname(ROOT), "tools", "trickplay.swift")
TOOL = os.path.join(os.path.dirname(ROOT), "tools", "build", "trickplay")

_lock = threading.Lock()
_busy = set()


def key_for(tid, ep_id=""):
    k = f"{tid}__{ep_id}" if ep_id else tid
    return re.sub(r"[^A-Za-z0-9_.-]", "_", k)


def info(key):
    """{interval, count} once frames exist, else None."""
    try:
        with open(os.path.join(TRICK_DIR, key, "meta.json")) as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return None


def frame_path(key, n):
    if not re.match(r"^[A-Za-z0-9_.-]+$", key):
        return None
    p = os.path.join(TRICK_DIR, key, f"{int(n):05d}.jpg")
    return p if os.path.isfile(p) else None


def _tool():
    if not os.path.exists(TOOL) or os.path.getmtime(TOOL) < os.path.getmtime(TOOL_SRC):
        os.makedirs(os.path.dirname(TOOL), exist_ok=True)
        r = subprocess.run(["swiftc", "-O", TOOL_SRC, "-o", TOOL], capture_output=True, text=True, timeout=900)
        if r.returncode:
            raise RuntimeError(r.stderr.strip()[-400:])
    return TOOL


def _mkv_job(path, job_path):
    tracks, _, _ = mkv.packets(path, [])
    v = next((t for t in tracks.values() if t["type"] == "video"), None)
    if not v or v["codec"] not in ("V_MPEG4/ISO/AVC", "V_MPEGH/ISO/HEVC") or not v.get("_private"):
        raise RuntimeError(f"unsupported video codec {v and v['codec']}")
    _, _, pk = mkv.packets(path, [v["number"]])
    keys = [(t / 1000.0, p, s) for p, s, t, k in pk[v["number"]] if k]
    if not keys:
        raise RuntimeError("no keyframes found")
    dur = max(t for _, _, t, _ in pk[v["number"]]) / 1000.0
    codec = b"hvc1" if "HEVC" in v["codec"] else b"avc1"
    with open(path, "rb") as f, open(job_path, "wb") as out:
        out.write(b"NXTP" + codec + struct.pack(">II", v.get("width", 1920), v.get("height", 1080)))
        out.write(struct.pack(">I", len(v["_private"])) + v["_private"])
        n = int(dur // INTERVAL) + 1
        out.write(struct.pack(">I", n))
        j = 0
        for i in range(n):
            target = i * INTERVAL + 1
            while j + 1 < len(keys) and keys[j + 1][0] <= target:
                j += 1
            _, pos, size = keys[j]
            f.seek(pos)
            out.write(struct.pack(">II", i, size) + f.read(size))
    return n


def _build(key, path):
    out = os.path.join(TRICK_DIR, key)
    tmp = out + ".part"
    shutil.rmtree(tmp, ignore_errors=True)
    tool = _tool()
    if path.lower().endswith((".mkv", ".webm")):
        with tempfile.TemporaryDirectory() as td:
            job = os.path.join(td, "job.bin")
            _mkv_job(path, job)
            r = subprocess.run([tool, "raw", job, tmp, str(WIDTH)], capture_output=True, text=True, timeout=3600)
    else:
        r = subprocess.run([tool, "asset", path, tmp, str(INTERVAL), str(WIDTH)], capture_output=True, text=True, timeout=3600)
    frames = sorted(x for x in os.listdir(tmp) if x.endswith(".jpg")) if os.path.isdir(tmp) else []
    if not frames:
        raise RuntimeError((r.stdout + r.stderr).strip()[-300:] or "no frames")
    with open(os.path.join(tmp, "meta.json"), "w") as f:
        json.dump({"interval": INTERVAL, "count": int(frames[-1][:5]) + 1, "width": WIDTH, "height": WIDTH * 9 // 16}, f)
    shutil.rmtree(out, ignore_errors=True)
    os.rename(tmp, out)
    return len(frames)


def ensure(key, path):
    """Start building frames for `path` in the background if they don't exist yet."""
    if not path or info(key):
        return
    with _lock:
        if key in _busy:
            return
        _busy.add(key)

    def run():
        try:
            print(f"[trickplay] {key}: {_build(key, path)} frames")
        except Exception as e:  # noqa: BLE001
            print(f"[trickplay] {key}: failed: {e}")
        finally:
            with _lock:
                _busy.discard(key)

    threading.Thread(target=run, daemon=True).start()


def warm(items):
    """Build frames for [(key, path), ...] one at a time in a background thread (at CDN start)."""
    def run():
        for key, path in items:
            if not path or info(key):
                continue
            with _lock:
                if key in _busy:
                    continue
                _busy.add(key)
            try:
                print(f"[trickplay] {key}: {_build(key, path)} frames")
            except Exception as e:  # noqa: BLE001
                print(f"[trickplay] {key}: failed: {e}")
            finally:
                with _lock:
                    _busy.discard(key)
    threading.Thread(target=run, daemon=True).start()
