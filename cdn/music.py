"""NEXUS Music — two live recordings from the Internet Archive.

* A fixed line-up (SHOWS): one Grateful Dead soundboard (archive.org/details/GratefulDead) and the
  Jazz Alliance at Jonesboro Public Library, 2011 (archive.org/details/ja2011-09-27). Tracks are the
  items' VBR MP3 streams.
* Artwork: images from the collection / item itself, cached locally.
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
import re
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
VERSION = 2
# (item, artist, logo (item, file), photo (item, file))
SHOWS = [
    ("gd1978-06-04.sbd.cantor.miller.94407.sbeok.flac16", "Grateful Dead",
     (COLLECTION, "GratefulDead_Logo.jpg"), (COLLECTION, "gdmain2.jpg")),
    ("ja2011-09-27", "Jazz Alliance",
     ("ja2011-09-27", "Jazz_Alliance-621.jpg"), ("ja2011-09-27", "Ron_Horton-681.jpg")),
]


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
        """Download the shows' artwork once (small JPEGs) so the app loads it from the CDN."""
        for item, name in [a for s in SHOWS for a in (s[2], s[3])]:
            dest = os.path.join(self.art_dir, name)
            if os.path.exists(dest):
                continue
            try:
                with self.get(f"https://archive.org/download/{item}/{urllib.parse.quote(name)}",
                              timeout=25, headers={"User-Agent": UA}) as r, open(dest + ".part", "wb") as f:
                    shutil.copyfileobj(r, f)
                os.replace(dest + ".part", dest)
                try:
                    import roku_images
                    roku_images.make_roku_safe(dest, keep_name=True)     # baseline JPEG for every Roku
                except Exception:  # noqa: BLE001
                    pass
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

    @staticmethod
    def _title_from_name(name):
        """'ja2011-09-27d1t02_There_Will_Never_Be_Another_You.mp3' -> 'There Will Never Be Another You'."""
        base = os.path.splitext(name)[0]
        base = re.sub(r"^.*?d\d+t\d+[_ -]*", "", base)
        base = base.replace("_", " ").strip()
        if base.lower() == "talk":
            return "Talk"
        return (base[:1].upper() + base[1:]) if base else name

    def _show(self, ident, idx, artist="", logo=None, photo=None):
        meta = self._json(f"https://archive.org/metadata/{urllib.parse.quote(ident)}")
        md = meta.get("metadata", {})
        pick = lambda k: (md.get(k)[0] if isinstance(md.get(k), list) else md.get(k)) or ""
        tracks = []
        for f in meta.get("files", []):
            if f.get("format") != "VBR MP3":
                continue
            size = float(f.get("size") or 0)
            length = self._secs(f.get("length"))
            tracks.append({"title": (f.get("title") or self._title_from_name(f["name"])).strip(),
                           "kbps": int(size * 8 / length / 1000) if length else 0,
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
        return {"id": ident, "artist": artist or pick("creator"), "title": pick("title"), "date": pick("date")[:10],
                "venue": pick("venue"), "location": pick("coverage"), "source": kind, "tracks": tracks,
                "duration": round(sum(t["length"] for t in tracks)),
                "logo": (logo or (COLLECTION, LOGOS[0]))[1], "photo": (photo or (COLLECTION, PHOTOS[0]))[1],
                "page": f"https://archive.org/details/{ident}"}

    def build(self, force=False):
        today = date.today().isoformat()
        with self.lock:
            if self.building or (not force and self.cache.get("version") == VERSION and self.cache.get("shows")):
                return
            self.building = True
        try:
            self._artwork()
            shows = []
            for i, (ident, artist, logo, photo) in enumerate(SHOWS):
                try:
                    shows.append(self._show(ident, i, artist, logo, photo))
                except Exception as e:  # noqa: BLE001
                    print(f"[music] {ident}: {e}")
            with self.lock:
                self.cache = {"day": today, "version": VERSION, "shows": shows}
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
        if self.cache.get("version") != VERSION or not self.cache.get("shows"):
            threading.Thread(target=self.build, daemon=True).start()
            t0 = time.time()
            while time.time() - t0 < wait and (self.building or not self.cache.get("shows")):
                time.sleep(0.3)
                if not self.building and self.cache.get("version") == VERSION:
                    break
        out = []
        for s in self.cache.get("shows", []):
            out.append(dict(s, logo=f"{base}/media/images/music/{s['logo']}", photo=f"{base}/media/images/music/{s['photo']}",
                            tracks=[dict(t, url=f"{base}/api/music/stream/{urllib.parse.quote(t['name'])}?u=" + urllib.parse.quote(t["src"], safe=""),
                                         spectrum=f"{base}/api/music/spectrum?u=" + urllib.parse.quote(t["src"], safe=""))
                                    for t in s["tracks"]]))
        return {"shows": out, "building": self.building, "error": self.error,
                "credit": "Live recordings courtesy of the Internet Archive (Grateful Dead, Jazz Alliance) — streamed for non-commercial listening."}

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
