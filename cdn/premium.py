"""Premium titles: bought with a purchase PIN, streamed as AES-128 encrypted HLS.

Each premium title is a normal catalogue title (db.json) with a "premium" block, for example
{"price": "£2.99", "key": "notld"}. Its video exists only as an encrypted HLS ladder in
media/premium/<key>/: every fMP4 segment is AES-128-CBC encrypted (the init segments stay clear),
and each media playlist carries #EXT-X-KEY:METHOD=AES-128,URI="__KEY__". There is no clear copy
on the CDN, so a player needs the 16-byte key, which only comes from /premium/<token>/<key>/key.

The token is signed (HMAC-SHA256) and names the viewer, the title and an expiry. The CDN hands one
out from /api/playback only when that viewer has bought the title, and checks it again on every
playlist, segment and key request (playlists are rewritten so the key URI carries the token).

The purchase PIN is set in the CDN admin and kept as a salted PBKDF2 hash. Five wrong PINs lock
purchases on that TV for five minutes. Purchases are simulated: a correct PIN unlocks the title
for that viewer and no money moves.

State (keys, signing secret, PIN hash, purchases) lives in data/premium_state.json, which is
git-ignored, like the encrypted media and the downloaded sources in premium_src/.

    python3 cdn/premium.py encrypt <key> <source.mp4> <heights e.g. 1080,720,480,360>
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
MEDIA_DIR = os.path.join(HERE, "media", "premium")
STATE = os.path.join(HERE, "data", "premium_state.json")
TOKEN_TTL = 8 * 3600            # long enough for a film with pauses
MAX_FAILS, LOCK_SECS = 5, 300

_lock = threading.Lock()


def _load():
    try:
        with open(STATE) as f:
            s = json.load(f)
    except (OSError, ValueError):
        s = {}
    s.setdefault("secret", secrets.token_hex(32))
    s.setdefault("keys", {})
    s.setdefault("pin", None)
    s.setdefault("purchases", {})
    s.setdefault("fails", {})
    return s


def _save(s):
    tmp = STATE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(s, f, indent=2)
    os.replace(tmp, STATE)


_state = _load()
if not os.path.exists(STATE):           # keep the signing secret stable from the first start
    _save(_state)


def _mutate(fn):
    """Re-read the file, apply fn, save: the CDN and an `encrypt` run never undo each other's changes."""
    global _state
    with _lock:
        s = _load()
        out = fn(s)
        _save(s)
        _state = s
        return out


# ---------------------------------------------------------------- PIN
def _hash(pin, salt):
    return hashlib.pbkdf2_hmac("sha256", pin.encode(), bytes.fromhex(salt), 200_000).hex()


def set_pin(pin):
    if not re.fullmatch(r"\d{4}", str(pin or "")):
        raise ValueError("PIN must be 4 digits")
    salt = secrets.token_hex(16)

    def fn(s):
        s["pin"] = {"salt": salt, "hash": _hash(str(pin), salt), "set": int(time.time())}
        s["fails"] = {}
    _mutate(fn)


def clear_pin():
    def fn(s):
        s["pin"] = None
        s["fails"] = {}
    _mutate(fn)


def has_pin():
    return bool(_state.get("pin"))


def check_pin(viewer, pin):
    """(ok, error message). Counts wrong PINs per viewer and locks for a while after too many."""
    now = time.time()

    def fn(s):
        f = s["fails"].get(viewer) or {"n": 0, "until": 0}
        if f.get("until", 0) > now:
            return False, f"Too many wrong PINs. Try again in {int((f['until'] - now) // 60) + 1} min."
        p = s.get("pin")
        if not p:
            return False, "Purchases are off. Set a purchase PIN in the CDN admin first."
        if re.fullmatch(r"\d{4}", str(pin or "")) and hmac.compare_digest(_hash(str(pin), p["salt"]), p["hash"]):
            s["fails"].pop(viewer, None)
            return True, ""
        f["n"] = f.get("n", 0) + 1
        if f["n"] >= MAX_FAILS:
            f = {"n": 0, "until": now + LOCK_SECS}
            msg = "Too many wrong PINs. Purchases are locked for 5 minutes."
        else:
            msg = f"Wrong PIN. {MAX_FAILS - f['n']} tries left."
        s["fails"][viewer] = f
        return False, msg
    return _mutate(fn)


# ---------------------------------------------------------------- purchases
def owned(viewer, tid):
    return bool(viewer) and tid in (_state["purchases"].get(viewer) or {})


def buy(viewer, tid):
    _mutate(lambda s: s["purchases"].setdefault(viewer, {}).__setitem__(tid, int(time.time())))


def purchases():
    return {v: dict(p) for v, p in _state["purchases"].items()}


def reset_purchases(viewer=None):
    def fn(s):
        if viewer:
            s["purchases"].pop(viewer, None)
        else:
            s["purchases"] = {}
    _mutate(fn)


# ---------------------------------------------------------------- tokens
def _b64(b):
    return base64.urlsafe_b64encode(b).decode().rstrip("=")


def make_token(viewer, tid, key):
    body = _b64(json.dumps({"v": viewer, "t": tid, "k": key, "e": int(time.time()) + TOKEN_TTL},
                           separators=(",", ":")).encode())
    sig = _b64(hmac.new(bytes.fromhex(_state["secret"]), body.encode(), hashlib.sha256).digest()[:18])
    return f"{body}.{sig}"


def read_token(token, key):
    """The token's claims when it is genuine, unexpired, for this media key and the title is still owned."""
    try:
        body, sig = token.split(".", 1)
        good = _b64(hmac.new(bytes.fromhex(_state["secret"]), body.encode(), hashlib.sha256).digest()[:18])
        if not hmac.compare_digest(sig, good):
            return None
        c = json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))
    except (ValueError, TypeError):
        return None
    if c.get("k") != key or c.get("e", 0) < time.time() or not owned(c.get("v"), c.get("t")):
        return None
    return c


def media_key(key):
    k = _state["keys"].get(key) or _load()["keys"].get(key)       # a title encrypted while the CDN runs
    return bytes.fromhex(k) if k else None


def ready(key):
    return bool(media_key(key)) and os.path.isfile(os.path.join(MEDIA_DIR, key, "master.m3u8"))


def master_path(token, key):
    return f"/premium/{token}/{key}/master.m3u8"


def resolve(key, rel):
    """Absolute path of a file inside media/premium/<key>/, or None when it escapes the folder."""
    base = os.path.realpath(os.path.join(MEDIA_DIR, key))
    full = os.path.realpath(os.path.join(base, rel))
    return full if full.startswith(base + os.sep) and os.path.isfile(full) else None


def playlist(full, key_url):
    with open(full) as f:
        return f.read().replace("__KEY__", key_url)


# ---------------------------------------------------------------- encrypting a ladder
def _aes(data_in, data_out, key, iv):
    subprocess.run(["openssl", "enc", "-aes-128-cbc", "-K", key.hex(), "-iv", iv.hex(), "-in", data_in, "-out", data_out],
                   check=True, capture_output=True)


def encrypt(key, source, heights):
    """Make the HLS ladder of source with tools/hls_ladder, then encrypt it into media/premium/<key>/."""
    import hls
    tool = hls._tool() if hasattr(hls, "_tool") else hls.TOOL
    work = tempfile.mkdtemp(prefix=f"premium-{key}-", dir=os.path.join(HERE, "premium_src"))
    try:
        proc = subprocess.run([tool, "asset", source, work, heights], capture_output=True, text=True)
        last = (proc.stdout.strip().splitlines() or ["{}"])[-1]
        res = json.loads(last) if last.startswith("{") else {}
        if proc.returncode != 0 or not res.get("ok"):
            raise RuntimeError(f"hls_ladder failed: {last or proc.stderr[-400:]}")
        aes = _state["keys"].get(key)
        aes = bytes.fromhex(aes) if aes else secrets.token_bytes(16)
        n = 0
        for dirpath, _, files in os.walk(work):
            for name in files:
                if not name.endswith(".m3u8"):
                    continue
                pl = os.path.join(dirpath, name)
                lines = open(pl).read().splitlines()
                if not any(l.startswith("#EXTINF") for l in lines):
                    continue                                  # the master playlist
                seq = next((int(l.split(":", 1)[1]) for l in lines if l.startswith("#EXT-X-MEDIA-SEQUENCE:")), 0)
                out, keyed = [], False
                for l in lines:
                    if l and not l.startswith("#"):
                        seg = os.path.join(dirpath, l)
                        enc = seg + ".enc"
                        _aes(seg, enc, aes, seq.to_bytes(16, "big"))   # IV = media sequence number (no IV attribute)
                        os.replace(enc, seg)
                        seq, n = seq + 1, n + 1
                    elif not keyed and l.startswith("#EXTINF"):
                        out.append('#EXT-X-KEY:METHOD=AES-128,URI="__KEY__"')   # after EXT-X-MAP: init stays clear
                        keyed = True
                    out.append(l)
                with open(pl, "w") as f:
                    f.write("\n".join(out) + "\n")
        dest = os.path.join(MEDIA_DIR, key)
        if os.path.exists(dest):
            shutil.rmtree(dest)
        os.makedirs(MEDIA_DIR, exist_ok=True)
        shutil.move(work, dest)
        _mutate(lambda s: s["keys"].__setitem__(key, aes.hex()))
        return {"key": key, "segments": n, "duration": res.get("duration"),
                "levels": [r.get("height") for r in res.get("renditions", [])]}
    finally:
        if os.path.exists(work):
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "encrypt":
        sys.path.insert(0, HERE)
        print(json.dumps(encrypt(sys.argv[2], os.path.abspath(sys.argv[3]), sys.argv[4])))
    else:
        print(__doc__)
