"""Live traffic metering for the NEXUS CDN (feeds the admin Monitor tab and the player's stats overlay).

Every byte the CDN sends for media (local files, audio relay, HLS relay) is counted per
(client, resource). A sampler thread turns the running total into a per-second throughput
series; ad impressions are timestamped for an impressions-per-minute series.
"""
import collections
import threading
import time


class Meter:
    def __init__(self):
        self.lock = threading.Lock()
        self.total = 0
        self.started = time.time()
        self.streams = {}                       # (client, resource) -> dict
        self.per_resource = collections.Counter()
        self.series = collections.deque(maxlen=180)   # (t, bytes/s) for the last 3 minutes
        self.impressions = collections.deque(maxlen=5000)
        self._last_total = 0
        threading.Thread(target=self._sampler, daemon=True).start()

    def add(self, client, resource, kind, n, pos=None, size=None):
        if n <= 0:
            return
        now = time.time()
        with self.lock:
            self.total += n
            self.per_resource[resource] += n
            s = self.streams.get((client, resource))
            if not s:
                s = self.streams[(client, resource)] = {"client": client, "resource": resource, "kind": kind, "bytes": 0,
                                                        "first": now, "last": now, "window": collections.deque()}
            s["bytes"] += n
            s["last"] = now
            if pos is not None and size:
                s["pos"], s["size"] = pos, size     # read position in the file (single files: buffer estimate)
            s["window"].append((now, n))
            while s["window"] and now - s["window"][0][0] > 5:
                s["window"].popleft()

    def impression(self):
        with self.lock:
            self.impressions.append(time.time())

    def _sampler(self):
        while True:
            time.sleep(1)
            now = time.time()
            with self.lock:
                self.series.append((round(now), self.total - self._last_total))
                self._last_total = self.total
                for k in [k for k, s in self.streams.items() if now - s["last"] > 60]:
                    del self.streams[k]

    @staticmethod
    def _rate(s, now):
        w = [n for t, n in s["window"] if now - t <= 5]
        span = min(5.0, max(1.0, now - s["first"]))
        return int(sum(w) * 8 / span)

    def active(self, client=None, idle=12):
        """Streams that moved data within `idle` seconds (players fetch in bursts)."""
        now = time.time()
        with self.lock:
            out = []
            for s in self.streams.values():
                if now - s["last"] > idle or (client and s["client"] != client):
                    continue
                out.append({"client": s["client"], "resource": s["resource"], "kind": s["kind"], "bytes": s["bytes"],
                            "bps": self._rate(s, now), "since": int(s["first"]), "last": round(now - s["last"], 1),
                            "pos": s.get("pos"), "size": s.get("size")})
        out.sort(key=lambda x: -x["bps"])
        return out

    def snapshot(self):
        now = time.time()
        with self.lock:
            series = list(self.series)
            imps = list(self.impressions)
            per = self.per_resource.most_common(12)
            total = self.total
        per_min = []
        for m in range(29, -1, -1):
            lo, hi = now - (m + 1) * 60, now - m * 60
            per_min.append(sum(1 for t in imps if lo <= t < hi))
        return {"now": int(now), "uptime": int(now - self.started), "totalBytes": total,
                "bpsNow": int(sum(b for _, b in series[-3:]) * 8 / max(1, len(series[-3:]))),
                "series": [b * 8 for _, b in series], "impressionsPerMinute": per_min,
                "impressionsLastMinute": per_min[-1], "topResources": per}
