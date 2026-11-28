"""Network lab: limit the CDN's bandwidth to one TV (or all) to test adaptive streaming.

Each TV (by IP address) gets a token bucket: an allowance of `kbps` that refills continuously
and is shared by all of that TV's connections (Roku fetches audio and video segments in
parallel, so a per-connection limit would let it through at twice the rate). Every piece of
media the CDN sends draws from the bucket; when it is empty the sender sleeps until the
allowance has refilled. Pieces are small (16 KB) while a limit is on, so the data arrives
smoothly the way slow Wi-Fi delivers it, not in bursts.

Optional: extra latency before each media response (a distant or congested network).

Staircase test: the limit steps down by `stepPct` every `stepSec` seconds to `toKbps`, then (if
`upAgain`) back up to where it started. netmon logs every level switch with the limit in force.
"""
import threading
import time

PIECE = 16 * 1024
MIN_KBPS = 100


class Shaper:
    def __init__(self):
        self.lock = threading.Lock()
        self.enabled = False
        self.target = "*"            # "*" = every TV, else one IP address
        self.kbps = 8000
        self.latency_ms = 0
        self.changed_at = time.time()
        self.buckets = {}            # ip -> [tokens (bytes), last refill time]
        self.ramp = None             # staircase state, see start_ramp
        threading.Thread(target=self._ramp_loop, name="shaper-ramp", daemon=True).start()

    # ------------------------------------------------------------------ config
    def config(self):
        with self.lock:
            r = dict(self.ramp) if self.ramp else None
            return {"enabled": self.enabled, "target": self.target, "kbps": self.kbps, "latencyMs": self.latency_ms,
                    "changedAt": self.changed_at, "ramp": r}

    def update(self, body):
        with self.lock:
            if "target" in body:
                self.target = str(body["target"] or "*")
            if "latencyMs" in body:
                self.latency_ms = max(0, min(2000, int(body["latencyMs"] or 0)))
            if "enabled" in body:
                self.enabled = bool(body["enabled"])
                if not self.enabled:
                    self.ramp = None
            if "kbps" in body:
                self._set_kbps(body["kbps"])
            self.changed_at = time.time()
        return self.config()

    def _set_kbps(self, v):
        self.kbps = max(MIN_KBPS, min(1_000_000, int(float(v or 0))))
        self.buckets.clear()                 # start the new rate from a clean slate
        self.changed_at = time.time()

    def start_ramp(self, from_kbps, to_kbps, step_pct=15, step_sec=30, up_again=True):
        with self.lock:
            self.enabled = True
            self._set_kbps(from_kbps)
            self.ramp = {"from": int(from_kbps), "to": int(max(MIN_KBPS, to_kbps)), "stepPct": float(step_pct),
                         "stepSec": float(step_sec), "upAgain": bool(up_again), "direction": "down",
                         "next": time.time() + float(step_sec), "started": time.time(), "steps": 0}
        return self.config()

    def stop_ramp(self):
        with self.lock:
            self.ramp = None
        return self.config()

    def _ramp_loop(self):
        while True:
            time.sleep(0.5)
            with self.lock:
                r = self.ramp
                if not r or time.time() < r["next"]:
                    continue
                f = 1 - r["stepPct"] / 100
                if r["direction"] == "down":
                    nxt = self.kbps * f
                    if nxt <= r["to"]:
                        nxt = r["to"]
                        r["direction"] = "up" if r["upAgain"] else "done"
                else:
                    nxt = self.kbps / f
                    if nxt >= r["from"]:
                        nxt = r["from"]
                        r["direction"] = "done"
                self._set_kbps(nxt)
                r["steps"] += 1
                if r["direction"] == "done":
                    self.ramp = None
                else:
                    r["next"] = time.time() + r["stepSec"]

    # ------------------------------------------------------------------ shaping
    def limit_for(self, ip):
        """kbps in force for this TV, or 0 for unlimited."""
        if self.enabled and (self.target in ("*", "", None) or self.target == ip):
            return self.kbps
        return 0

    def piece_size(self, ip, default):
        return PIECE if self.limit_for(ip) else default

    def delay(self, ip):
        """Extra latency before a media response (seconds)."""
        if self.enabled and self.latency_ms and (self.target in ("*", "", None) or self.target == ip):
            time.sleep(self.latency_ms / 1000)

    def consume(self, ip, n):
        """Block until `n` bytes may go to `ip` at its limit."""
        kbps = self.limit_for(ip)
        if not kbps or n <= 0:
            return
        rate = kbps * 1000 / 8                       # bytes per second
        burst = max(PIECE, rate * 0.1)               # at most 100 ms worth of data at once
        now = time.time()
        with self.lock:
            b = self.buckets.get(ip)
            if not b:
                b = self.buckets[ip] = [burst, now]
            b[0] = min(burst, b[0] + (now - b[1]) * rate)
            b[1] = now
            b[0] -= n                                # reserve; a negative balance is the wait
            wait = -b[0] / rate if b[0] < 0 else 0
        if wait > 0:
            time.sleep(min(wait, 30))
