"""Kick chat for the Live section (read-only), through Kick's official developer API.

How it works (https://docs.kick.com):
1. The CDN gets an App Access Token (OAuth client credentials) for the Kick app you registered at
   https://kick.com/settings/developer: POST https://id.kick.com/oauth/token.
2. When a Roku opens a Kick stream, the CDN looks up the channel's broadcaster_user_id
   (GET /public/v1/channels?slug=) and subscribes the app to its `chat.message.sent` event
   (POST /public/v1/events/subscriptions, method "webhook"). Subscriptions are kept; Kick drops them
   itself after a day of failed deliveries, so they are checked again every 10 minutes while watched.
3. Kick POSTs every chat message to the app's webhook URL. That URL must be public, so it points at
   a tunnel (Cloudflare Tunnel, ngrok…) to THIS module's own small listener on port 8789, which
   answers only POST /kick/webhook. The rest of the CDN (admin, media, API) is never exposed.
   Each delivery is checked against Kick's RSA signature (SHA-256, PKCS#1 v1.5, key from
   GET /public/v1/public-key) and dropped if it doesn't verify.
4. Messages are kept per channel (the last 150) and the Roku polls GET /api/live/chat/<liveId>?since=.

NEXUS never posts to chat (that would need a Kick login). The client secret lives in db.json
(git-ignored) and is never sent back to the admin page in full.
"""
import base64
import collections
import hashlib
import hmac
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import tls
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API = "https://api.kick.com/public/v1"
TOKEN_URL = "https://id.kick.com/oauth/token"
WEBHOOK_PATH = "/kick/webhook"
DEFAULT_PORT = 8789
KEEP = 150                    # messages kept per channel
MAX_BODY = 64 * 1024          # a chat message is a few hundred bytes
CHECK_EVERY = 600             # re-check a watched channel's subscription (seconds)
IDLE_AFTER = 120              # a channel nobody polled for this long is "not watched"


# ---------------------------------------------------------------- TLS (certificates always checked)
_CTX = tls.CONTEXT


# ---------------------------------------------------------------- RSA signature check (stdlib only)
def _der(buf, i):
    """One DER element at buf[i]: (tag, content start, content end)."""
    tag = buf[i]
    n = buf[i + 1]
    j = i + 2
    if n & 0x80:
        k = n & 0x7F
        n = int.from_bytes(buf[j:j + k], "big")
        j += k
    return tag, j, j + n


def rsa_public_key(pem):
    """(n, e) from a PEM "PUBLIC KEY" (SubjectPublicKeyInfo) or "RSA PUBLIC KEY" (PKCS#1)."""
    body = "".join(l for l in pem.strip().splitlines() if not l.startswith("-----"))
    der = base64.b64decode(body)
    tag, s, e = _der(der, 0)                       # outer SEQUENCE
    t2, s2, e2 = _der(der, s)
    if t2 == 0x30:                                 # SPKI: AlgorithmIdentifier, then BIT STRING
        t3, s3, e3 = _der(der, e2)
        der, s = der[s3 + 1:e3], 0                 # skip the BIT STRING's unused-bits byte
        tag, s, e = _der(der, 0)
        t2, s2, e2 = _der(der, s)
    n = int.from_bytes(der[s2:e2], "big")
    t3, s3, e3 = _der(der, e2)
    return n, int.from_bytes(der[s3:e3], "big")


_SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


def rsa_verify(key, message, signature):
    """RSASSA-PKCS1-v1_5 with SHA-256."""
    n, e = key
    k = (n.bit_length() + 7) // 8
    if len(signature) != k:
        return False
    em = pow(int.from_bytes(signature, "big"), e, n).to_bytes(k, "big")
    t = _SHA256_PREFIX + hashlib.sha256(message).digest()
    if k < len(t) + 11:
        return False
    want = b"\x00\x01" + b"\xff" * (k - len(t) - 3) + b"\x00" + t
    return hmac.compare_digest(em, want)


# ---------------------------------------------------------------- chat
EMOTE = re.compile(r"\[emote:(\d+):([^\]]*)\]")


def clean_text(s):
    """Kick writes emotes as [emote:<id>:<name>]; the TV shows the name."""
    return EMOTE.sub(lambda m: m.group(2) or "emote", s or "").strip()[:400]


class KickChat:
    def __init__(self, db):
        self.db = db
        self.lock = threading.Lock()
        self.token = ""
        self.token_until = 0
        self.key = None                    # (n, e)
        self.key_at = 0
        self.ids = {}                      # slug -> broadcaster_user_id
        self.checked = {}                  # broadcaster id -> last subscription check
        self.subscribed = {}               # broadcaster id -> subscription id
        self.polled = {}                   # broadcaster id -> last time a TV asked
        self.rooms = collections.defaultdict(lambda: collections.deque(maxlen=KEEP))
        self.seq = 0
        self.seen = collections.deque(maxlen=1000)
        self.errors = {}                   # slug -> last error
        self.last_event = 0
        self.events = 0
        self.rejected = 0
        self.listener = None
        self.listen_error = ""
        self.busy = set()

    # ---- settings (db.data["kickApp"]: clientId, clientSecret, webhookPort)
    def cfg(self):
        return self.db.data.setdefault("kickApp", {})

    def configured(self):
        c = self.cfg()
        return bool(c.get("clientId") and c.get("clientSecret"))

    def port(self):
        try:
            return int(self.cfg().get("webhookPort") or DEFAULT_PORT)
        except ValueError:
            return DEFAULT_PORT

    def public_cfg(self):
        c = self.cfg()
        sec = c.get("clientSecret") or ""
        return {"clientId": c.get("clientId", ""), "secretSet": bool(sec),
                "secretHint": ("…" + sec[-4:]) if len(sec) >= 8 else ("set" if sec else ""),
                "webhookPort": self.port(), "publicUrl": c.get("publicUrl", "")}

    def update_cfg(self, body):
        with self.db.lock:
            c = self.cfg()
            for k in ("clientId", "publicUrl"):
                if k in body:
                    c[k] = str(body[k] or "").strip()[:300]
            if body.get("clientSecret"):                 # blank = keep the saved secret
                c["clientSecret"] = str(body["clientSecret"]).strip()[:300]
            if body.get("webhookPort"):
                c["webhookPort"] = int(body["webhookPort"])
            self.db.save()
        with self.lock:
            self.token, self.token_until = "", 0
            self.checked.clear()
            self.errors.clear()

    # ---- HTTP to Kick
    def _http(self, method, url, data=None, headers=None, timeout=12):
        req = urllib.request.Request(url, data=data, method=method, headers=dict(headers or {}, **{"User-Agent": "NEXUS-CDN"}))
        with urllib.request.urlopen(req, timeout=timeout, context=_CTX) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else {})

    def _token(self):
        with self.lock:
            if self.token and time.time() < self.token_until - 60:
                return self.token
        c = self.cfg()
        form = urllib.parse.urlencode({"grant_type": "client_credentials", "client_id": c.get("clientId", ""),
                                       "client_secret": c.get("clientSecret", "")}).encode()
        try:
            _, j = self._http("POST", TOKEN_URL, form, {"Content-Type": "application/x-www-form-urlencoded",
                                                        "Accept": "application/json"})
        except urllib.error.HTTPError as e:
            raise RuntimeError(f"Kick refused the app credentials (HTTP {e.code}); check the client ID and secret") from None
        tok = j.get("access_token") or ""
        if not tok:
            raise RuntimeError("Kick sent no access token")
        with self.lock:
            self.token = tok
            self.token_until = time.time() + int(j.get("expires_in") or 3600)
        return tok

    def _api(self, method, path, body=None, retry=True):
        tok = self._token()
        data = json.dumps(body).encode() if body is not None else None
        hdr = {"Authorization": "Bearer " + tok, "Accept": "application/json"}
        if data is not None:
            hdr["Content-Type"] = "application/json"
        try:
            return self._http(method, API + path, data, hdr)[1]
        except urllib.error.HTTPError as e:
            if e.code == 401 and retry:
                with self.lock:
                    self.token_until = 0
                return self._api(method, path, body, False)
            detail = ""
            try:
                detail = (json.loads(e.read() or b"{}").get("message") or "")[:160]
            except Exception:  # noqa: BLE001
                pass
            raise RuntimeError(f"Kick API {method} {path.split('?')[0]}: HTTP {e.code} {detail}".strip()) from None

    def broadcaster(self, slug):
        if slug in self.ids:
            return self.ids[slug]
        j = self._api("GET", "/channels?slug=" + urllib.parse.quote(slug))
        rows = j.get("data") or []
        if not rows:
            raise RuntimeError(f"Kick has no channel '{slug}'")
        bid = int(rows[0]["broadcaster_user_id"])
        self.ids[slug] = bid
        return bid

    def _ensure(self, slug):
        """Look up the channel and make sure the app is subscribed to its chat (background)."""
        try:
            bid = self.broadcaster(slug)
            subs = self._api("GET", f"/events/subscriptions?broadcaster_user_id={bid}").get("data") or []
            have = next((s for s in subs if s.get("event") == "chat.message.sent" or s.get("name") == "chat.message.sent"), None)
            if have:
                sid = have.get("id") or have.get("subscription_id") or "?"
            else:
                j = self._api("POST", "/events/subscriptions", {"broadcaster_user_id": bid, "method": "webhook",
                                                                "events": [{"name": "chat.message.sent", "version": 1}]})
                row = (j.get("data") or [{}])[0]
                if row.get("error"):
                    raise RuntimeError(f"Kick refused the chat subscription: {row['error']}")
                sid = row.get("subscription_id") or "?"
                print(f"[kick chat] subscribed to {slug} (broadcaster {bid})")
            with self.lock:
                self.subscribed[bid] = sid
                self.checked[bid] = time.time()
                self.errors.pop(slug, None)
        except Exception as e:  # noqa: BLE001
            with self.lock:
                self.errors[slug] = str(e)
                self.checked[self.ids.get(slug, slug)] = time.time() - CHECK_EVERY + 60   # retry in a minute
            print(f"[kick chat] {slug}: {e}")
        finally:
            with self.lock:
                self.busy.discard(slug)

    # ---- the TV asks for new messages
    def poll(self, slug, since=0):
        if not self.configured():
            return {"status": "setup", "note": "Kick chat isn't set up on the CDN (Admin › Live › Kick chat).", "messages": [], "seq": since}
        if self.listener is None:
            return {"status": "error", "note": self.listen_error or "The chat webhook listener isn't running.", "messages": [], "seq": since}
        bid = self.ids.get(slug)
        now = time.time()
        with self.lock:
            due = bid is None or now - self.checked.get(bid, 0) > CHECK_EVERY
            if due and slug not in self.busy:
                self.busy.add(slug)
                threading.Thread(target=self._ensure, args=(slug,), daemon=True).start()
            err = self.errors.get(slug)
            if bid is not None:
                self.polled[bid] = now
                msgs = [m for m in self.rooms[bid] if m["seq"] > since]
            else:
                msgs = []
            sub = bid is not None and bid in self.subscribed
        if err:
            return {"status": "error", "note": err, "messages": msgs, "seq": self.seq}
        if not sub:
            return {"status": "connecting", "note": "Connecting to Kick chat…", "messages": msgs, "seq": self.seq}
        note = "" if self.events else "Waiting for Kick to deliver chat (check the tunnel to the webhook port)."
        return {"status": "ok", "note": note, "messages": msgs[-40:], "seq": self.seq}

    # ---- webhooks from Kick
    def _public_key(self, force=False):
        if self.key and not force and time.time() - self.key_at < 86400:
            return self.key
        _, j = self._http("GET", API + "/public-key", headers={"Accept": "application/json"})
        self.key = rsa_public_key((j.get("data") or {}).get("public_key") or "")
        self.key_at = time.time()
        return self.key

    def verify(self, headers, body):
        mid = headers.get("Kick-Event-Message-Id") or ""
        ts = headers.get("Kick-Event-Message-Timestamp") or ""
        sig = headers.get("Kick-Event-Signature") or ""
        if not (mid and ts and sig):
            return False
        try:
            raw = base64.b64decode(sig)
        except ValueError:
            return False
        signed = mid.encode() + b"." + ts.encode() + b"." + body
        if rsa_verify(self._public_key(), signed, raw):
            return True
        return rsa_verify(self._public_key(force=True), signed, raw)     # the key may have been rotated

    def deliver(self, headers, body):
        """A verified webhook body. Returns True when it was a chat message we kept."""
        if (headers.get("Kick-Event-Type") or "") != "chat.message.sent":
            return False
        mid = headers.get("Kick-Event-Message-Id") or ""
        j = json.loads(body)
        b = j.get("broadcaster") or {}
        s = j.get("sender") or {}
        ident = s.get("identity") or {}
        text = clean_text(j.get("content"))
        if not text:
            return False
        with self.lock:
            if mid in self.seen:
                return False
            self.seen.append(mid)
            self.seq += 1
            self.rooms[int(b.get("user_id") or 0)].append({
                "seq": self.seq, "user": (s.get("username") or "?")[:40],
                "color": ident.get("username_color") or "#C8A45C",
                "badges": [x.get("type") for x in (ident.get("badges") or []) if x.get("type")][:3],
                "text": text, "at": j.get("created_at") or ""})
            self.last_event = time.time()
            self.events += 1
        return True

    # ---- the public-facing listener (only POST /kick/webhook)
    def start_listener(self, host="0.0.0.0"):
        chat = self

        class Hook(BaseHTTPRequestHandler):
            server_version = "NEXUS-Kick-Webhook"
            sys_version = ""

            def log_message(self, *a):
                pass

            def _reply(self, code, text=""):
                data = text.encode()
                self.send_response(code)
                self.send_header("Content-Type", "text/plain")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                self._reply(200 if self.path == "/" else 404, "NEXUS Kick chat webhook" if self.path == "/" else "")

            def do_POST(self):
                if self.path.split("?")[0] != WEBHOOK_PATH:
                    return self._reply(404)
                n = int(self.headers.get("Content-Length") or 0)
                if n <= 0 or n > MAX_BODY:
                    return self._reply(413)
                body = self.rfile.read(n)
                try:
                    ok = chat.verify(self.headers, body)
                except Exception as e:  # noqa: BLE001
                    print(f"[kick chat] signature check failed: {e}")
                    ok = False
                if not ok:
                    chat.rejected += 1
                    return self._reply(401)
                try:
                    chat.deliver(self.headers, body)
                except Exception as e:  # noqa: BLE001
                    print(f"[kick chat] bad webhook body: {e}")
                self._reply(200, "ok")

        try:
            srv = ThreadingHTTPServer((host, self.port()), Hook)
        except OSError as e:
            self.listen_error = f"Can't listen on port {self.port()}: {e}"
            print(f"[kick chat] {self.listen_error}")
            return
        self.listener = srv
        threading.Thread(target=srv.serve_forever, daemon=True).start()

    def status(self):
        with self.lock:
            return {"config": self.public_cfg(), "configured": self.configured(),
                    "listening": self.listener is not None, "listenError": self.listen_error,
                    "webhookPath": WEBHOOK_PATH, "events": self.events, "rejected": self.rejected,
                    "lastEvent": int(self.last_event),
                    "channels": [{"slug": s, "broadcaster": b, "subscribed": b in self.subscribed,
                                  "watched": time.time() - self.polled.get(b, 0) < IDLE_AFTER,
                                  "messages": len(self.rooms.get(b) or [])} for s, b in self.ids.items()],
                    "errors": dict(self.errors)}

    def test(self):
        """Admin's Test button: credentials -> token -> public key."""
        if not self.configured():
            return {"ok": False, "error": "Enter the client ID and secret first."}
        try:
            with self.lock:
                self.token_until = 0
            self._token()
            self._public_key(force=True)
            return {"ok": True, "message": "Kick accepted the app credentials and the signing key loaded."}
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "error": str(e)}
