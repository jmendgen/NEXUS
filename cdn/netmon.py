"""Wi-Fi playback monitoring: what each TV experiences on the home network (admin Monitor tab).

Three sources per device:
* Player telemetry (POST /api/telemetry every 5 s while the player is open): HLS level playing,
  the TV's measured throughput, seconds buffered ahead, rebuffers / stall time, start-up time, level
  switches, and every downloaded segment with its size and download time (= real Wi-Fi speed).
  Every 30 s it adds the TV's own connection info (roDeviceInfo.GetConnectionInfo: SSID, protocol,
  signal, quality, ...).
* Ping from the CDN Mac to the TV every 5 s: round-trip time, jitter and packet loss on the Wi-Fi.
* Roku ECP /query/device-info every 5 minutes: network name and type, 5 GHz support, model.

Everything is kept in memory (last 10 minutes per device).
"""
import collections
import re
import statistics
import subprocess
import threading
import time
import urllib.request

HISTORY = 120          # samples (5 s each) = 10 minutes
SEG_SECONDS = 6.0      # NEXUS ladder segment length


def _num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


class NetMonitor:
    def __init__(self):
        self.lock = threading.Lock()
        self.devices = {}
        self.limit_info = lambda ip: (0, 0)      # set by server.py: (Network lab kb/s for this TV, time of last change)
        self.switches = collections.deque(maxlen=200)   # level switch log for the Network lab
        threading.Thread(target=self._pinger, name="netmon-ping", daemon=True).start()

    # ------------------------------------------------------------------ input
    def record(self, ip, body):
        body = {str(k).lower(): v for k, v in (body or {}).items()}
        key = str(body.get("device") or ip)
        now = time.time()
        limit, changed = self.limit_info(ip)
        with self.lock:
            d = self.devices.get(key)
            if not d:
                d = self.devices[key] = {"key": key, "ip": ip, "first": now, "samples": collections.deque(maxlen=HISTORY),
                                         "segments": collections.deque(maxlen=80), "events": collections.deque(maxlen=40),
                                         "pings": collections.deque(maxlen=24), "info": {}, "ecp": {}, "ecpAt": 0,
                                         "last": {}}
            d["ip"] = ip
            d["seen"] = now
            prev = d["last"]
            if body.get("name"):
                d["info"]["name"] = body["name"]
            for k in ("model", "modelname", "os", "net", "link"):
                if body.get(k) not in (None, "", {}):
                    d["info"][k] = body[k]
            height = int(_num(body.get("height")))
            # events: level switches, rebuffers, start / stop
            title = body.get("title") or ""
            if title and title != prev.get("title"):
                d["events"].appendleft({"t": now, "kind": "start", "text": f"Started {title}"})
            lim = f" · limit {limit / 1000:.1f} Mb/s" if limit else ""
            if height and prev.get("height") and height != prev.get("height") and title == prev.get("title"):
                arrow = "up" if height > prev["height"] else "down"
                d["events"].appendleft({"t": now, "kind": arrow, "text": f"Playing {prev['height']}p → {height}p{lim}"})
                self._switch(d, now, "playing", prev["height"], height, limit, changed, title)
            if int(_num(body.get("rebuffers"))) > int(_num(prev.get("rebuffers"))) and title == prev.get("title"):
                d["events"].appendleft({"t": now, "kind": "stall", "text": "Rebuffering: the buffer ran empty"})
            if body.get("state") == "closed":
                d["events"].appendleft({"t": now, "kind": "stop", "text": f"Stopped {title or 'playback'}"})
            if body.get("state") == "error":
                d["events"].appendleft({"t": now, "kind": "error", "text": "Playback error"})
            for s in body.get("segments") or []:
                b, ms = _num(s.get("bytes")), _num(s.get("ms"))
                if b <= 0 or ms <= 0:
                    continue

                d["segments"].append({"t": now, "bytes": int(b), "ms": int(ms), "height": int(_num(s.get("height"))),
                                      "audio": bool(s.get("audio")) or int(_num(s.get("type"))) == 1,
                                      "levelBps": int(_num(s.get("bps"))), "kbps": int(b * 8 / ms),
                                      "realtime": round(ms / 1000 / SEG_SECONDS, 2), "start": _num(s.get("start"))})
            sample = {"t": now, "state": body.get("state", ""), "height": height, "limit": limit,
                      "measuredBps": int(_num(body.get("measuredbps"))), "levelBps": int(_num(body.get("levelbps"))),
                      "bufferAhead": round(_num(body.get("bufferahead"), -1), 1), "bufferPct": body.get("bufferpct")}
            d["samples"].append(sample)
            d["last"] = dict(body, height=height, title=title, t=now)
        self._maybe_ecp(key)

    def _switch(self, d, now, what, frm, to, limit, changed, title):
        """One entry in the Network lab switch log (lock held)."""
        segs = [s for s in d["segments"] if now - s["t"] < 30 and not s.get("audio")]
        self.switches.appendleft({
            "t": int(now), "device": d["info"].get("name") or d["ip"], "ip": d["ip"], "title": title, "what": what,
            "from": frm, "to": to, "direction": "up" if to > frm else "down", "limitKbps": limit,
            "afterChange": round(now - changed, 1) if limit and changed else None,
            "wifiKbps": int(statistics.median([s["kbps"] for s in segs])) if segs else None,
            "bufferAhead": self._buffer(d, now),
            "rebuffers": int(_num(d["last"].get("rebuffers")))})

    def cdn_fetch(self, ip, height, seg=0):
        """The CDN served a video segment of `height`p to `ip`: a change is the player's ABR decision."""
        now = time.time()
        with self.lock:
            d = max((x for x in self.devices.values() if x["ip"] == ip), key=lambda x: x.get("seen", 0), default=None)
            if not d:
                return
            was = d.get("cdnHeight")
            d["cdnHeight"], d["cdnHeightAt"] = height, now
            if seg:
                d["cdnSegEnd"] = seg * SEG_SECONDS          # media time the CDN has sent up to
            if was and was != height and now - d.get("seen", 0) < 30:
                limit, changed = self.limit_info(ip)
                lim = f" · limit {limit / 1000:.1f} Mb/s" if limit else ""
                d["events"].appendleft({"t": now, "kind": "up" if height > was else "down",
                                        "text": f"Fetching {was}p → {height}p{lim}"})
                self._switch(d, now, "fetching", was, height, limit, changed, d["last"].get("title", ""))

    @staticmethod
    def _buffer(d, now):
        """Seconds buffered: the player's figure, else the CDN's (last segment sent minus playhead)."""
        b = _num(d["last"].get("bufferahead"), -1)
        if b >= 0:
            return round(b, 1)
        if d.get("cdnSegEnd") and d["last"].get("t"):
            pos = _num(d["last"].get("position"))
            if d["last"].get("state") == "playing":
                pos += now - d["last"]["t"]
            return round(max(0.0, d["cdnSegEnd"] - pos), 1)
        return -1

    def switch_log(self):
        with self.lock:
            return list(self.switches)

    # ------------------------------------------------------------------ probes
    def _pinger(self):
        while True:
            time.sleep(5)
            now = time.time()
            with self.lock:
                targets = [(k, d["ip"]) for k, d in self.devices.items() if now - d.get("seen", 0) < 90]
            for key, ip in targets:
                rtt = self._ping(ip)
                with self.lock:
                    if key in self.devices:
                        self.devices[key]["pings"].append((now, rtt))

    @staticmethod
    def _ping(ip):
        try:
            r = subprocess.run(["ping", "-c", "1", "-W", "1000", "-q", ip], capture_output=True, text=True, timeout=3)
            m = re.search(r"= [\d.]+/([\d.]+)/", r.stdout)
            return float(m.group(1)) if r.returncode == 0 and m else None
        except Exception:  # noqa: BLE001
            return None

    def _maybe_ecp(self, key):
        with self.lock:
            d = self.devices.get(key)
            if not d or time.time() - d["ecpAt"] < 300:
                return
            d["ecpAt"] = time.time()
            ip = d["ip"]

        def run():
            info = {}
            try:
                with urllib.request.urlopen(f"http://{ip}:8060/query/device-info", timeout=3) as r:
                    xml = r.read().decode("utf-8", "replace")
                for tag in ("model-name", "friendly-device-name", "software-version", "network-type", "network-name",
                            "has-wifi-5G-support", "wifi-driver", "supports-ethernet", "uptime"):
                    m = re.search(rf"<{tag}>([^<]*)</{tag}>", xml)
                    if m:
                        info[tag] = m.group(1)
            except Exception:  # noqa: BLE001
                pass
            with self.lock:
                if key in self.devices:
                    self.devices[key]["ecp"] = info
        threading.Thread(target=run, daemon=True).start()

    # ------------------------------------------------------------------ output
    def snapshot(self, cdn_rates=None, streams=None):
        now = time.time()
        out = []
        with self.lock:
            devs = [dict(d, samples=list(d["samples"]), segments=list(d["segments"]), events=list(d["events"]),
                         pings=list(d["pings"]), last=dict(d["last"]), info=dict(d["info"]), ecp=dict(d["ecp"]))
                    for d in self.devices.values() if now - d.get("seen", 0) < 3600]
        for d in sorted(devs, key=lambda x: -x["seen"]):
            last = d["last"]
            segs = [s for s in d["segments"] if now - s["t"] < 120]
            vsegs = [s for s in segs if not s.get("audio")]      # small audio segments understate the Wi-Fi speed
            seg_kbps = [s["kbps"] for s in vsegs[-12:]]
            pings = [p for _, p in d["pings"][-12:]]
            ok = [p for p in pings if p is not None]
            net = d["info"].get("net") or {}
            ecp = d["ecp"]
            online = now - d["seen"] < 15 and last.get("state") not in ("closed",)
            wifi = {
                "ssid": net.get("ssid") or net.get("name") or ecp.get("network-name", ""),
                "type": net.get("type") or ecp.get("network-type", ""),
                "protocol": net.get("protocol", ""), "quality": net.get("quality", ""),
                "signal": net.get("signal"), "linkMbps": net.get("expectedThroughput"),
                "gateway": net.get("gateway", ""), "supports5G": ecp.get("has-wifi-5G-support") == "true",
            }
            wifi["band"] = self._band(wifi, net)
            ping = {"avg": round(statistics.mean(ok), 1) if ok else None, "max": round(max(ok), 1) if ok else None,
                    "jitter": round(statistics.pstdev(ok), 1) if len(ok) > 1 else None,
                    "loss": round(100 * (len(pings) - len(ok)) / len(pings)) if pings else None, "n": len(pings)}
            entry = {
                "key": d["key"], "ip": d["ip"], "online": online, "seen": int(d["seen"]),
                "name": d["info"].get("name") or ecp.get("friendly-device-name") or d["ip"],
                "model": d["info"].get("modelname") or ecp.get("model-name") or d["info"].get("model", ""),
                "os": self._os(d["info"].get("os")) or ecp.get("software-version", ""),
                "simulator": "Simulator" in (d["info"].get("name") or "") or "Simulator" in ecp.get("friendly-device-name", ""),
                "title": last.get("title", ""), "mode": last.get("mode", ""), "state": last.get("state", ""),
                "format": last.get("format", ""), "position": round(_num(last.get("position"))),
                "duration": round(_num(last.get("duration"))),
                "height": last.get("height") or 0, "levelBps": int(_num(last.get("levelbps"))),
                "measuredBps": int(_num(last.get("measuredbps"))),
                "bufferAhead": round(_num(last.get("bufferahead"), -1), 1), "bufferPct": last.get("bufferpct"),
                "rebuffers": int(_num(last.get("rebuffers"))), "stallMs": int(_num(last.get("stallms"))),
                "ttffMs": int(_num(last.get("ttffms"), -1)), "switches": int(_num(last.get("switches"))),
                "segKbpsMedian": int(statistics.median(seg_kbps)) if seg_kbps else None,
                "segKbpsMin": min(seg_kbps) if seg_kbps else None,
                "realtime": round(statistics.mean(s["realtime"] for s in vsegs[-12:]), 2) if vsegs else None,
                "cdnBps": (cdn_rates or {}).get(d["ip"], 0),
                "wifi": wifi, "ping": ping,
                "limitKbps": self.limit_info(d["ip"])[0],
                "fetchingHeight": d.get("cdnHeight") if now - d.get("cdnHeightAt", 0) < 60 else None,
                "history": [{"t": int(s["t"]), "h": s["height"], "m": s["measuredBps"], "l": s["levelBps"], "b": s["bufferAhead"],
                             "x": s.get("limit", 0)}
                            for s in d["samples"]],
                "segments": [dict(s, t=int(s["t"])) for s in segs[-15:]][::-1],
                "events": [dict(e, t=int(e["t"])) for e in d["events"][:12]],
            }
            # single files: Roku reports no buffer level, but the CDN knows how far into the file it has sent
            if entry["bufferAhead"] < 0 and entry["format"] == "hls":
                segs_sent = [(st["last"], int(m.group(1)) * SEG_SECONDS) for st in streams or [] if st["client"] == d["ip"]
                             for m in [re.search(r"/hls/[^/]+/\d+p/seg(\d+)\.m4s", st["resource"] or "")] if m]
                if segs_sent:                        # newest video segment sent (not the furthest: seeks)
                    entry["bufferAhead"] = round(max(0.0, min(segs_sent)[1] - _num(last.get("position"))), 1)
                    entry["bufferEstimated"] = True
            if entry["bufferAhead"] < 0 and entry["format"] in ("mp4", "mkv") and entry["duration"]:
                url = last.get("url", "")
                for st in streams or []:
                    if st["client"] == d["ip"] and st.get("size") and st["resource"] and st["resource"].split("/")[-1] in url:
                        ahead = st["pos"] / st["size"] * entry["duration"] - _num(last.get("position"))
                        entry["bufferAhead"] = round(max(0.0, ahead), 1)
                        entry["bufferEstimated"] = True
                        break
            entry["ladder"] = self._ladder(last.get("url", ""))
            with self.lock:                          # keep the last ladder this TV played for the slider ticks
                live = self.devices.get(d["key"])
                if live is not None:
                    if entry["ladder"]:
                        live["lastLadder"] = (entry["ladder"], entry["title"])
                    elif live.get("lastLadder"):
                        entry["ladder"], entry["ladderTitle"] = live["lastLadder"]
            entry["advice"] = self._advice(entry)
            out.append(entry)
        return out

    @staticmethod
    def _ladder(url):
        """Levels of the HLS ladder this TV is playing: [{height, bandwidth}] (slider ticks)."""
        m = re.search(r"/media/hls/([^/]+)/master\.m3u8", url or "")
        if not m:
            return []
        try:
            import json, os
            with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "media", "hls", m.group(1), "meta.json")) as f:
                return [{"height": r["height"], "bandwidth": r["bandwidth"], "average": r["average"]}
                        for r in json.load(f)["renditions"]]
        except Exception:  # noqa: BLE001
            return []

    @staticmethod
    def _os(v):
        if isinstance(v, dict):
            return ".".join(str(v.get(k)) for k in ("major", "minor", "revision") if v.get(k) not in (None, "")) or ""
        return str(v or "")

    @staticmethod
    def _band(wifi, net):
        text = " ".join(str(x) for x in (wifi["ssid"], wifi["protocol"], net.get("band", ""), net.get("frequency", ""))).lower()
        compact = text.replace(" ", "")
        if "2.4" in compact:
            return "2.4 GHz"
        if "5ghz" in compact or "5g" in compact or "802.11ac" in compact:
            return "5 GHz"
        return ""

    @staticmethod
    def _advice(e):
        tips = []
        w = e["wifi"]
        if w["band"] == "2.4 GHz" and w["supports5G"]:
            tips.append(f"Connected on 2.4 GHz ('{w['ssid']}') although this Roku supports 5 GHz: 5 GHz is usually "
                        "2-4× faster and less crowded at TV distance.")
        top = e["segKbpsMedian"]
        if top and e["levelBps"] and top * 1000 < e["levelBps"] * 1.2:
            tips.append(f"Wi-Fi delivers ~{top / 1000:.1f} Mb/s per segment, little headroom over the {e['levelBps'] / 1e6:.1f} Mb/s "
                        "level playing: expect it to step down if the signal dips.")
        if e["ping"]["loss"]:
            tips.append(f"{e['ping']['loss']}% of pings to the TV were lost: weak or congested Wi-Fi.")
        if e["ping"]["avg"] and e["ping"]["avg"] > 60:
            tips.append(f"Round trip to the TV averages {e['ping']['avg']} ms (good home Wi-Fi is under 10 ms; "
                        "Roku Wi-Fi power saving adds some).")
        if e["rebuffers"]:
            tips.append(f"Playback stalled {e['rebuffers']}× ({e['stallMs'] / 1000:.1f} s) since this title started.")
        if 0 <= e["bufferAhead"] < 6 and e["state"] == "playing":
            tips.append("Less than one segment buffered: the player is only just keeping up.")
        if e["format"] in ("mp4", "mkv") and e["mode"] == "content":
            tips.append("Playing a single file: its adaptive ladder isn't ready yet, so it can't step down on weak Wi-Fi.")
        return tips
