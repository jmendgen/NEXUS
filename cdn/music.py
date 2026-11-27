"""NEXUS Music — live recordings from the Internet Archive's Grateful Dead collection.

* Picks 5 random shows per day from the most-played part of the collection
  (https://archive.org/details/GratefulDead) and lists their tracks (VBR MP3 streams).
* Artwork: the collection's own images (Steal Your Face logo + band photos), cached locally.
* Spectrum: Roku's Audio node doesn't expose PCM, so the CDN analyses the playing track
  (decode with macOS afconvert -> numpy FFT -> 24 log-spaced bands at 10 fps). Only the
  band data is kept; the audio itself is never stored.

The Grateful Dead permit free, NON-COMMERCIAL streaming of these recordings (soundboards are
stream-only), so the Music section carries no ads and audio is only ever streamed.
"""
import hashlib
import json
import os
import random
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.parse
from datetime import date

import numpy as np

UA = "NexusCDN/1.0 (personal media server; Grateful Dead live streams from the Internet Archive)"
COLLECTION = "GratefulDead"
LOGOS = ["GratefulDead_Logo.jpg", "GratefulDeadLogo.jpg", "GratefulDead.jpg"]
PHOTOS = ["gdmain2.jpg", "gdmain.jpg", "gdmain3.jpg", "gd1970-02-11.jpg", "gd.jpg", "Billbongo.jpg"]
BANDS, FPS, SR = 24, 10, 22050


class Music:
    def __init__(self, https_get, data_dir, media_dir):
        self.get = https_get
        self.cache_path = os.path.join(data_dir, "music_cache.json")
        self.spec_dir = os.path.join(data_dir, "spectrum")
        self.art_dir = os.path.join(media_dir, "images", "music")
        os.makedirs(self.spec_dir, exist_ok=True)
        os.makedirs(self.art_dir, exist_ok=True)
        self.lock = threading.Lock()
        self.building = False
        self.error = ""
        self.analysing = {}
        self.cache = {}
        if os.path.exists(self.cache_path):
            try:
                with open(self.cache_path, encoding="utf-8") as f:
                    self.cache = json.load(f)
            except (OSError, json.JSONDecodeError):
                self.cache = {}

    # ------------------------------------------------------------ archive.org
    def _json(self, url):
        with self.get(url, timeout=25, headers={"User-Agent": UA, "Accept": "application/json"}) as r:
            return json.loads(r.read().decode("utf-8", "replace"))

    def _artwork(self):
        """Download the collection artwork once (small JPEGs) so the app loads it from the CDN."""
        for name in LOGOS + PHOTOS:
            dest = os.path.join(self.art_dir, name)
            if os.path.exists(dest):
                continue
            try:
                with self.get(f"https://archive.org/download/{COLLECTION}/{urllib.parse.quote(name)}",
                              timeout=25, headers={"User-Agent": UA}) as r, open(dest + ".part", "wb") as f:
                    shutil.copyfileobj(r, f)
                os.replace(dest + ".part", dest)
            except Exception as e:  # noqa: BLE001
                print(f"[music] artwork {name}: {e}")

    @staticmethod
    def _secs(v):
        s = str(v or "0").strip()
        try:
            if ":" in s:
                t = 0.0
                for p in s.split(":"):
                    t = t * 60 + float(p)
                return t
            return float(s)
        except ValueError:
            return 0.0

    def _show(self, ident, idx):
        meta = self._json(f"https://archive.org/metadata/{urllib.parse.quote(ident)}")
        md = meta.get("metadata", {})
        pick = lambda k: (md.get(k)[0] if isinstance(md.get(k), list) else md.get(k)) or ""
        tracks = []
        for f in meta.get("files", []):
            if f.get("format") != "VBR MP3":
                continue
            tracks.append({"title": (f.get("title") or os.path.splitext(f["name"])[0]).strip(),
                           "track": f.get("track", ""), "name": f["name"],
                           "length": round(self._secs(f.get("length")), 1),
                           "src": f"https://archive.org/download/{urllib.parse.quote(ident)}/{urllib.parse.quote(f['name'])}"})
        def order(t):
            try:
                return (0, int(str(t["track"]).split("/")[0]))
            except ValueError:
                return (1, t["name"])
        tracks.sort(key=order)
        src = pick("source").lower()
        kind = "SBD" if "sbd" in ident.lower() or "soundboard" in src else "MTX" if "matrix" in src else "AUD"
        return {"id": ident, "title": pick("title"), "date": pick("date")[:10], "venue": pick("venue"),
                "location": pick("coverage"), "source": kind, "tracks": tracks,
                "duration": round(sum(t["length"] for t in tracks)),
                "logo": LOGOS[idx % len(LOGOS)], "photo": PHOTOS[idx % len(PHOTOS)],
                "page": f"https://archive.org/details/{ident}"}

    def build(self, force=False):
        today = date.today().isoformat()
        with self.lock:
            if self.building or (not force and self.cache.get("day") == today and self.cache.get("shows")):
                return
            self.building = True
        try:
            self._artwork()
            params = urllib.parse.urlencode([("q", f"collection:{COLLECTION} AND mediatype:etree"), ("fl[]", "identifier"),
                                             ("rows", "400"), ("sort[]", "downloads desc"), ("output", "json")])
            docs = self._json("https://archive.org/advancedsearch.php?" + params)["response"]["docs"]
            rng = random.Random(today if not force else time.time())
            rng.shuffle(docs)
            shows = []
            for d in docs:
                if len(shows) >= 5:
                    break
                try:
                    s = self._show(d["identifier"], len(shows))
                    if len(s["tracks"]) >= 3:
                        shows.append(s)
                except Exception as e:  # noqa: BLE001
                    print(f"[music] {d['identifier']}: {e}")
            shows.sort(key=lambda s: s["date"])
            with self.lock:
                self.cache = {"day": today, "shows": shows}
                with open(self.cache_path + ".tmp", "w", encoding="utf-8") as f:
                    json.dump(self.cache, f)
                os.replace(self.cache_path + ".tmp", self.cache_path)
                self.error = ""
        except Exception as e:  # noqa: BLE001
            self.error = str(e)
            print(f"[music] build failed: {e}")
        finally:
            with self.lock:
                self.building = False

    def shows(self, base, wait=20):
        today = date.today().isoformat()
        if self.cache.get("day") != today or not self.cache.get("shows"):
            threading.Thread(target=self.build, daemon=True).start()
            t0 = time.time()
            while time.time() - t0 < wait and (self.building or not self.cache.get("shows")):
                time.sleep(0.3)
                if not self.building and self.cache.get("day") == today:
                    break
        out = []
        for s in self.cache.get("shows", []):
            out.append(dict(s, logo=f"{base}/media/images/music/{s['logo']}", photo=f"{base}/media/images/music/{s['photo']}",
                            tracks=[dict(t, url=f"{base}/api/music/stream/{urllib.parse.quote(t['name'])}?u=" + urllib.parse.quote(t["src"], safe=""),
                                         spectrum=f"{base}/api/music/spectrum?u=" + urllib.parse.quote(t["src"], safe=""))
                                    for t in s["tracks"]]))
        return {"shows": out, "building": self.building, "error": self.error,
                "credit": "Grateful Dead live recordings courtesy of the Internet Archive — streamed for non-commercial listening."}

    def allowed(self, url):
        """Only proxy/analyse tracks that belong to the listed shows."""
        return any(t["src"] == url for s in self.cache.get("shows", []) for t in s["tracks"])

    # ------------------------------------------------------------ spectrum
    def _spec_path(self, url):
        return os.path.join(self.spec_dir, hashlib.sha1(url.encode()).hexdigest()[:20] + ".json")

    def spectrum(self, url):
        p = self._spec_path(url)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                return dict(json.load(f), state="ready")
        st = self.analysing.get(url)
        if st and st.startswith("error"):
            return {"state": "error", "error": st}
        if not st:
            self.analysing[url] = "running"
            threading.Thread(target=self._analyse, args=(url,), daemon=True).start()
        return {"state": "running"}

    def _analyse(self, url):
        work = tempfile.mkdtemp(prefix="nexus-spec-")
        try:
            mp3 = os.path.join(work, "t.mp3")
            with self.get(url, timeout=60, headers={"User-Agent": UA}) as r, open(mp3, "wb") as f:
                shutil.copyfileobj(r, f, 256 * 1024)
            wav = os.path.join(work, "t.wav")
            r = subprocess.run(["afconvert", "-f", "WAVE", "-d", f"LEI16@{SR}", mp3, wav], capture_output=True, text=True, timeout=900)
            if r.returncode != 0:
                raise RuntimeError(r.stderr.strip()[-200:])
            with open(wav, "rb") as f:
                raw = f.read()
            i = raw.find(b"data")
            ch = int.from_bytes(raw[22:24], "little") or 2
            x = np.frombuffer(raw[i + 8:], "<i2").astype(np.float32)
            x = x[: len(x) // ch * ch].reshape(-1, ch).mean(axis=1) / 32768.0
            hop, win = SR // FPS, 2048
            n = max(1, (len(x) - win) // hop)
            frames = np.lib.stride_tricks.as_strided(x, shape=(n, win), strides=(x.strides[0] * hop, x.strides[0]))
            mag = np.abs(np.fft.rfft(frames * np.hanning(win), axis=1))
            freqs = np.fft.rfftfreq(win, 1 / SR)
            edges = np.geomspace(45, 10000, BANDS + 1)
            bands = np.stack([mag[:, (freqs >= lo) & (freqs < hi)].mean(axis=1) for lo, hi in zip(edges[:-1], edges[1:])], axis=1)
            db = 20 * np.log10(bands + 1e-6)
            db += np.linspace(0, 9, BANDS)                  # gentle tilt so highs aren't always tiny
            lo, hi = np.percentile(db, 8), np.percentile(db, 99.5)
            lvl = np.clip((db - lo) / max(1e-3, hi - lo), 0, 1)
            q = np.round(lvl * 9).astype(int)
            out = {"fps": FPS, "bands": BANDS, "frames": ["".join(map(str, row)) for row in q]}
            with open(self._spec_path(url), "w", encoding="utf-8") as f:
                json.dump(out, f)
            self.analysing.pop(url, None)
        except Exception as e:  # noqa: BLE001
            self.analysing[url] = f"error: {e}"
            print(f"[music] spectrum failed: {e}")
        finally:
            shutil.rmtree(work, ignore_errors=True)
