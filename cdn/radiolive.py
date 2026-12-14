"""Live radio for the BrightScript simulator only.

A real Roku plays a live station's Icecast/MP3 stream directly from the broadcaster. The simulator can't: its
Audio node (Howler.js on Web Audio) downloads a whole file before it plays, and a live stream never ends, so it
stays silent. For the simulator the CDN listens to the station itself while a simulator is tuned in, and hands
it the stream in finished pieces of about 12 seconds. The receiver plays them one after
another. Nothing is stored on disk; the reader stops a minute after the simulator stops asking.
"""
import threading
import time
import urllib.request

import tls

KEEP_SECONDS = 120            # rolling buffer per station
FIRST_SECONDS = 12            # first piece (and so roughly every piece): how far behind live the simulator plays
MIN_SECONDS = 3               # a later piece waits for at least this much new audio
MAX_SECONDS = 30
IDLE_STOP = 60                # stop reading a station nobody asked for this long


class _Station:
    def __init__(self, url):
        self.url = url
        self.buf = bytearray()
        self.start = 0            # absolute byte offset of buf[0]
        self.bps = 16000          # bytes per second (128 kb/s until the stream says otherwise)
        self.asked = time.time()
        self.error = ""
        self.cond = threading.Condition()
        self.alive = True
        threading.Thread(target=self._read, daemon=True).start()

    @property
    def end(self):
        return self.start + len(self.buf)

    def _read(self):
        try:
            req = urllib.request.Request(self.url, headers={"User-Agent": "NEXUS-CDN", "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=15, context=tls.CONTEXT) as r:
                try:
                    self.bps = max(4000, int(r.headers.get("icy-br") or 128) * 125)
                except ValueError:
                    pass
                while self.alive and time.time() - self.asked < IDLE_STOP:
                    data = r.read(8192)
                    if not data:
                        break
                    with self.cond:
                        self.buf += data
                        over = len(self.buf) - KEEP_SECONDS * self.bps
                        if over > 0:
                            del self.buf[:over]
                            self.start += over
                        self.cond.notify_all()
        except Exception as e:  # noqa: BLE001
            self.error = str(e)[:200]
        finally:
            self.alive = False
            with self.cond:
                self.cond.notify_all()


_BITRATES = {3: [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320],      # MPEG-1 Layer III
             2: [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160]}          # MPEG-2/2.5 Layer III
_RATES = {3: [44100, 48000, 32000], 2: [22050, 24000, 16000], 0: [11025, 12000, 8000]}


def _frame_len(data, i):
    """Length of the MPEG Layer III frame whose header is at data[i], or 0 if it isn't one."""
    if i + 4 > len(data) or data[i] != 0xFF or data[i + 1] & 0xE0 != 0xE0:
        return 0
    ver, layer = (data[i + 1] >> 3) & 3, (data[i + 1] >> 1) & 3
    br_i, sr_i, pad = data[i + 2] >> 4, (data[i + 2] >> 2) & 3, (data[i + 2] >> 1) & 1
    if ver == 1 or layer != 1 or br_i in (0, 15) or sr_i == 3:
        return 0
    br = _BITRATES[3 if ver == 3 else 2][br_i] * 1000
    sr = _RATES[ver][sr_i]
    return (144 if ver == 3 else 72) * br // sr + pad


def frame_start(data):
    """Offset of the first real MP3 frame (a piece cut mid-stream starts inside a frame). A header only
    counts when the next frame starts exactly where it ends, so audio bytes that look like one are skipped."""
    i = data.find(b"\xff")
    while 0 <= i < len(data) - 4:
        n = _frame_len(data, i)
        if n and _frame_len(data, i + n) and _frame_len(data, i + n + _frame_len(data, i + n)):
            return i
        i = data.find(b"\xff", i + 1)
    return 0


class LiveRelay:
    def __init__(self):
        self.lock = threading.Lock()
        self.stations = {}        # station id -> _Station
        self.cursor = {}          # (client ip, station id) -> next byte offset to hand out

    def piece(self, sid, url, client):
        """Next piece of the live stream for this simulator, as bytes (b"" when the station can't be reached).
        The first piece is the latest FIRST_SECONDS; every later one is whatever arrived since the previous
        piece, so the simulator stays about FIRST_SECONDS behind live with a short gap between pieces."""
        with self.lock:
            st = self.stations.get(sid)
            if st is None or not st.alive or st.url != url:
                st = self.stations[sid] = _Station(url)
                for k in [k for k in self.cursor if k[1] == sid]:
                    del self.cursor[k]
            st.asked = time.time()
            key = (client, sid)
            pos = self.cursor.get(key)
        with st.cond:
            first = pos is None or pos < st.start
            secs = FIRST_SECONDS if first else MIN_SECONDS
            deadline = time.time() + FIRST_SECONDS + 10
            # st.bps is only known once the stream's headers arrive, so the size is worked out on every pass
            while st.alive and time.time() < deadline and st.end - (st.start if first else pos) < secs * st.bps:
                st.cond.wait(0.5)
            need = secs * st.bps
            if first:
                pos = max(st.start, st.end - need)        # join FIRST_SECONDS behind the live edge
            data = bytes(st.buf[pos - st.start:pos - st.start + MAX_SECONDS * st.bps])
        with self.lock:
            self.cursor[key] = pos + len(data)
        return data[frame_start(data[:4096]):]

    def error(self, sid):
        st = self.stations.get(sid)
        return st.error if st else ""
