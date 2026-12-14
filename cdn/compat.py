"""Audio-compatibility copies for players that can't decode Dolby Digital.

Real Roku devices decode AC3 / E-AC3 (or pass it to an AV receiver), but BrightScript
Simulator plays video through Chromium, which has no Dolby decoder, so those titles are
silent there. For such files the CDN makes a *simulator copy*:

    original video packets (copied, never re-encoded)  +  stereo AAC made from the Dolby track

using macOS's own decoder (`afconvert`, AudioToolbox) and a streaming Matroska writer,
so even multi-GB films are converted with flat memory use. The original file is kept
for Roku; the app asks for the copy only when roDeviceInfo.CanDecodeAudio("ac3") is false.
"""
import mmap
import os
import shutil
import struct
import subprocess
import tempfile
import threading

import mkv

DOLBY_MKV = ("A_AC3", "A_EAC3")
DOLBY_MP4 = ("ac-3", "ec-3")
SIM_SAFE_AUDIO_MKV = ("A_AAC", "A_MPEG/L3", "A_OPUS", "A_VORBIS", "A_FLAC")


# ---------------------------------------------------------------- MP4 reading (mmap, no full load)
def _boxes(d, start, end):
    i = start
    while i + 8 <= end:
        size, typ = struct.unpack(">I4s", d[i:i + 8])
        hdr = 8
        if size == 1:
            size = struct.unpack(">Q", d[i + 8:i + 16])[0]
            hdr = 16
        elif size == 0:
            size = end - i
        if size < hdr:
            return
        yield typ.decode("latin-1"), i + hdr, i + size
        i += size


def _find(d, start, end, path):
    for typ, s, e in _boxes(d, start, end):
        if typ == path[0]:
            return (s, e) if len(path) == 1 else _find(d, s, e, path[1:])
    return None


def _esds_asc(d, s, e):
    i = s + 4
    def dlen(i):
        n = 0
        for _ in range(4):
            b = d[i]; i += 1
            n = (n << 7) | (b & 0x7F)
            if not b & 0x80:
                break
        return n, i
    while i < e:
        tag = d[i]
        n, i = dlen(i + 1)
        if tag == 0x03:
            fl = d[i + 2]; i += 3
            if fl & 0x80: i += 2
            if fl & 0x40: i += 1 + d[i]
            if fl & 0x20: i += 2
        elif tag == 0x04:
            i += 13
        elif tag == 0x05:
            return bytes(d[i:i + n])
        else:
            i += n
    return b""


def mp4_tracks(d):
    """Parse every track of an MP4 held in a buffer/mmap: codec info + sample table."""
    moov = _find(d, 0, len(d), ["moov"])
    if not moov:
        raise ValueError("not an MP4 (no moov box)")
    out = []
    for typ, ts, te in _boxes(d, *moov):
        if typ != "trak":
            continue
        mdia = _find(d, ts, te, ["mdia"])
        mdhd = _find(d, *mdia, ["mdhd"])
        v = d[mdhd[0]]
        timescale = struct.unpack(">I", d[mdhd[0] + (20 if v == 1 else 12):mdhd[0] + (24 if v == 1 else 16)])[0]
        hdlr = _find(d, *mdia, ["hdlr"])
        kind = bytes(d[hdlr[0] + 8:hdlr[0] + 12]).decode("latin-1")
        stbl = _find(d, *mdia, ["minf", "stbl"])
        tr = {"kind": kind, "timescale": timescale, "media_time": 0}
        elst = _find(d, ts, te, ["edts", "elst"])
        if elst:
            ev = d[elst[0]]
            n = struct.unpack(">I", d[elst[0] + 4:elst[0] + 8])[0]
            off = elst[0] + 8
            for _ in range(n):
                if ev == 1:
                    _, mt = struct.unpack(">Qq", d[off:off + 16]); off += 20
                else:
                    _, mt = struct.unpack(">Ii", d[off:off + 8]); off += 12
                if mt >= 0:
                    tr["media_time"] = mt
                    break
        stsd = _find(d, *stbl, ["stsd"])
        for fourcc, s, e in _boxes(d, stsd[0] + 8, stsd[1]):
            tr["fourcc"] = fourcc
            if fourcc in ("avc1", "avc3"):
                tr["width"], tr["height"] = struct.unpack(">HH", d[s + 24:s + 28])
                avcc = _find(d, s + 78, e, ["avcC"])
                tr["private"] = bytes(d[avcc[0]:avcc[1]]) if avcc else b""
            elif fourcc in ("mp4a", "ac-3", "ec-3"):
                tr["channels"] = struct.unpack(">H", d[s + 16:s + 18])[0]
                tr["rate"] = struct.unpack(">I", d[s + 24:s + 28])[0] >> 16
                if fourcc == "mp4a":
                    esds = _find(d, s + 28, e, ["esds"])
                    tr["private"] = _esds_asc(d, *esds) if esds else b""
            break

        def table(name, fmt):
            b = _find(d, *stbl, [name])
            if not b:
                return None, 0
            n = struct.unpack(">I", d[b[0] + 4:b[0] + 8])[0]
            return list(struct.iter_unpack(fmt, d[b[0] + 8:b[0] + 8 + n * struct.calcsize(fmt)])), d[b[0]]

        stts, _ = table("stts", ">II")
        ctts, ctts_v = table("ctts", ">II")
        stsc, _ = table("stsc", ">III")
        stss, _ = table("stss", ">I")
        stco, _ = table("stco", ">I")
        if stco is None:
            stco, _ = table("co64", ">Q")
        b = _find(d, *stbl, ["stsz"])
        fixed, count = struct.unpack(">II", d[b[0] + 4:b[0] + 12])
        sizes = [fixed] * count if fixed else list(struct.unpack(f">{count}I", d[b[0] + 12:b[0] + 12 + 4 * count]))
        offsets, si, ri = [], 0, 0
        for ci, (off,) in enumerate(stco, 1):
            while ri + 1 < len(stsc) and stsc[ri + 1][0] <= ci:     # stsc runs are sorted by first chunk: one pass
                ri += 1
            per = stsc[ri][1]
            for _ in range(per):
                if si >= count:
                    break
                offsets.append(off)
                off += sizes[si]
                si += 1
        dts, t = [], 0
        for n, delta in stts:
            for _ in range(n):
                dts.append(t); t += delta
        cto = [0] * count
        if ctts:
            k = 0
            for n, o in ctts:
                if ctts_v == 1 and o >= 0x80000000:
                    o -= 1 << 32
                for _ in range(n):
                    if k < count:
                        cto[k] = o
                    k += 1
        sync = {x[0] - 1 for x in stss} if stss else None
        tr["frame_dur"] = (stts[0][1] / timescale) if stts else 0
        tr["samples"] = [(offsets[i], sizes[i], (dts[i] + cto[i] - tr["media_time"]) * 1000.0 / timescale,
                          True if sync is None else i in sync) for i in range(min(count, len(offsets)))]
        out.append(tr)
    return out


# ---------------------------------------------------------------- streaming Matroska writer
def _eid(i):
    return i.to_bytes((i.bit_length() + 7) // 8, "big")


def _el(i, payload):
    return _eid(i) + (0x01 << 56 | len(payload)).to_bytes(8, "big") + payload


def _u(i, n, width=None):
    return _el(i, int(n).to_bytes(width or max(1, (int(n).bit_length() + 7) // 8), "big"))


def _f(i, x):
    return _el(i, struct.pack(">d", x))


def _s(i, s):
    return _el(i, s.encode("utf-8"))


class MkvWriter:
    """Writes clusters as they come; SeekHead/Cues/Segment size are patched at close()."""

    def __init__(self, path, tracks_el, duration_ms, title=""):
        self.f = open(path, "wb")
        self.f.write(_el(0x1A45DFA3, _u(0x4286, 1) + _u(0x42F7, 1) + _u(0x42F2, 4) + _u(0x42F3, 8) +
                         _s(0x4282, "matroska") + _u(0x4287, 4) + _u(0x4285, 2)))
        self.f.write(_eid(0x18538067))
        self.seg_size_pos = self.f.tell()
        self.f.write(b"\x01" + b"\x00" * 7)
        self.seg_start = self.f.tell()
        self.seekhead_pos = self.f.tell()
        self.f.write(self._seekhead(0, 0, 0))                     # placeholder, patched later
        self.pos_info = self.f.tell() - self.seg_start
        self.f.write(_el(0x1549A966, _u(0x2AD7B1, 1_000_000) + _f(0x4489, float(duration_ms)) +
                         _s(0x4D80, "nexus-compat") + _s(0x5741, "nexus-compat") + (_s(0x7BA9, title) if title else b"")))
        self.pos_tracks = self.f.tell() - self.seg_start
        self.f.write(tracks_el)
        self.cues = []

    @staticmethod
    def _seekhead(pi, pt, pc):
        return _el(0x114D9B74, b"".join(_el(0x4DBB, _el(0x53AB, _eid(i)) + _u(0x53AC, p, 8))
                                         for i, p in ((0x1549A966, pi), (0x1654AE6B, pt), (0x1C53BB6B, pc))))

    def cluster(self, tc_ms, blocks, cue=True):
        """blocks: list of (track, time_ms, keyframe, data)."""
        pos = self.f.tell() - self.seg_start
        body = [_u(0xE7, tc_ms)]
        for track, t, key, data in blocks:
            rel = int(round(t)) - tc_ms
            rel = max(-32768, min(32767, rel))
            body.append(_el(0xA3, bytes([0x80 | track]) + struct.pack(">hB", rel, 0x80 if key else 0) + data))
        self.f.write(_el(0x1F43B675, b"".join(body)))
        if cue:
            self.cues.append((tc_ms, pos))

    def close(self):
        pos_cues = self.f.tell() - self.seg_start
        self.f.write(_el(0x1C53BB6B, b"".join(_el(0xBB, _u(0xB3, t) + _el(0xB7, _u(0xF7, 1) + _u(0xF1, p, 8)))
                                              for t, p in self.cues)))
        end = self.f.tell()
        self.f.seek(self.seekhead_pos)
        self.f.write(self._seekhead(self.pos_info, self.pos_tracks, pos_cues))
        self.f.seek(self.seg_size_pos)
        self.f.write((0x01 << 56 | (end - self.seg_start)).to_bytes(8, "big"))
        self.f.close()


PREFERRED_LANGUAGE = "eng"          # overridden by settings.audioLanguage in server.py


def choose_audio(auds, prefer=None):
    """Pick the track to convert: 'Original' > preferred language > default flag > first."""
    prefer = (prefer or PREFERRED_LANGUAGE or "eng").lower()
    lang2 = {"eng": "en", "spa": "es", "fre": "fr", "fra": "fr", "ger": "de", "deu": "de", "ita": "it"}.get(prefer, prefer)
    def lang(a):
        return (a.get("language") or "").lower().split("-")[0]
    for test in (lambda a: "original" in (a.get("name") or "").lower() and lang(a) in (prefer, lang2),
                 lambda a: "original" in (a.get("name") or "").lower(),
                 lambda a: lang(a) in (prefer, lang2),
                 lambda a: a.get("default"),
                 lambda a: True):
        hit = [a for a in auds if test(a)]
        if hit:
            return hit[0]
    return None


# ---------------------------------------------------------------- detection
def inspect(path):
    """-> dict(needed, reason, container, video, audio) describing whether a compat copy is needed."""
    low = path.lower()
    if low.endswith((".mkv", ".webm")):
        info = mkv.probe(path)
        auds = [t for t in info["tracks"] if t["type"] == "audio"]
        vids = [t for t in info["tracks"] if t["type"] == "video"]
        dolby = [a for a in auds if a["codec"].startswith(DOLBY_MKV)]
        safe = [a for a in auds if a["codec"].startswith(SIM_SAFE_AUDIO_MKV)]
        ok_video = bool(vids) and vids[0]["codec"].startswith(("V_MPEG4/ISO/AVC", "V_VP9", "V_VP8", "V_AV1"))
        return {"container": "mkv", "needed": bool(dolby) and not safe and ok_video,
                "videoOk": ok_video, "audio": [a["codecName"] for a in auds],
                "reason": "Dolby audio only" if dolby and not safe else ""}
    if low.endswith((".mp4", ".m4v", ".mov")):
        with open(path, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as d:
            trs = mp4_tracks(d)
        auds = [t for t in trs if t["kind"] == "soun"]
        vids = [t for t in trs if t["kind"] == "vide"]
        dolby = [a for a in auds if a.get("fourcc") in DOLBY_MP4]
        safe = [a for a in auds if a.get("fourcc") in ("mp4a", ".mp3")]
        ok_video = bool(vids) and vids[0].get("fourcc") in ("avc1", "avc3")
        return {"container": "mp4", "needed": bool(dolby) and not safe and ok_video, "videoOk": ok_video,
                "audio": [a.get("fourcc") for a in auds], "reason": "Dolby audio only" if dolby and not safe else ""}
    return {"container": "other", "needed": False, "audio": [], "reason": ""}


# ---------------------------------------------------------------- conversion
def _adts(asc_rate_idx, channels, profile, frame):
    n = len(frame) + 7
    return bytes([0xFF, 0xF1, ((profile - 1) << 6) | (asc_rate_idx << 2) | (channels >> 2),
                  ((channels & 3) << 6) | (n >> 11), (n >> 3) & 0xFF, ((n & 7) << 5) | 0x1F, 0xFC]) + frame


TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")
DOLBY_TOOL = os.path.join(TOOLS, "build", "dolby2aac")


def _dolby_tool():
    """tools/build/dolby2aac (compiled from tools/dolby2aac.swift on first use)."""
    src = os.path.join(TOOLS, "dolby2aac.swift")
    if not os.path.exists(DOLBY_TOOL) or os.path.getmtime(DOLBY_TOOL) < os.path.getmtime(src):
        os.makedirs(os.path.dirname(DOLBY_TOOL), exist_ok=True)
        r = subprocess.run(["swiftc", "-O", src, "-o", DOLBY_TOOL], capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            raise RuntimeError("could not build dolby2aac (is Xcode / Command Line Tools installed?): " + r.stderr[-300:])
    return DOLBY_TOOL


def _decode_to_aac(es_path, out_m4a):
    """Dolby AC3/E-AC3 -> stereo AAC via macOS's E-AC3 decoder (tools/dolby2aac);
    other formats via afconvert."""
    if es_path.endswith((".ac3", ".ec3")):
        cmd = [_dolby_tool(), es_path, out_m4a, "192000"]
    else:
        cmd = ["afconvert", "-f", "m4af", "-d", "aac", "-b", "192000", es_path, out_m4a]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=7200)
    if r.returncode != 0 or not os.path.exists(out_m4a):
        raise RuntimeError("audio decode failed: " + (r.stderr or r.stdout).strip()[-300:])


def _write_compat(src_read, video, audio_pkts, aac_track, audio_offset_ms, out_path, title, duration_ms):
    """video: dict(codec, private, width, height, frame_ns, packets=[(pos,size,t_ms,key)])"""
    entries = [_el(0xAE, _u(0xD7, 1) + _u(0x73C5, 1) + _u(0x83, 1) + _u(0x9C, 0) + _s(0x86, video["codec"]) +
                   (_el(0x63A2, video["private"]) if video["private"] else b"") + _s(0x22B59C, "und") +
                   (_u(0x23E383, video["frame_ns"]) if video["frame_ns"] else b"") +
                   _el(0xE0, _u(0xB0, video["width"] or 1920) + _u(0xBA, video["height"] or 1080))),
               _el(0xAE, _u(0xD7, 2) + _u(0x73C5, 2) + _u(0x83, 2) + _u(0x9C, 0) + _s(0x86, "A_AAC") +
                   _el(0x63A2, aac_track["private"]) + _s(0x22B59C, "und") +
                   _el(0xE1, _f(0xB5, float(aac_track["rate"])) + _u(0x9F, 2)))]
    w = MkvWriter(out_path, _el(0x1654AE6B, b"".join(entries)), duration_ms, title)
    vp = video["packets"]
    keys = [i for i, p in enumerate(vp) if p[3]] or [0]
    if keys[0] != 0:
        keys = [0] + keys
    keys.append(len(vp))
    ai = 0
    m4a = aac_track["mm"]
    for g in range(len(keys) - 1):
        gop = vp[keys[g]:keys[g + 1]]
        # split very long GOPs so relative timecodes stay within int16 (±32 s)
        chunks, cur = [], []
        for p in gop:
            if cur and p[2] - cur[0][2] > 30000:
                chunks.append(cur); cur = []
            cur.append(p)
        chunks.append(cur)
        last_group = g == len(keys) - 2
        for ci, chunk in enumerate(chunks):
            tc = int(round(min(p[2] for p in chunk)))
            end_t = vp[keys[g + 1]][2] if keys[g + 1] < len(vp) else float("inf")
            if ci + 1 < len(chunks):
                end_t = chunks[ci + 1][0][2]
            blocks = []
            for p in chunk:
                while ai < len(audio_pkts) and audio_pkts[ai][2] + audio_offset_ms <= p[2]:
                    a = audio_pkts[ai]
                    blocks.append((2, max(tc, a[2] + audio_offset_ms), True, bytes(m4a[a[0]:a[0] + a[1]])))
                    ai += 1
                blocks.append((1, p[2], p[3], src_read(p[0], p[1])))
            while ai < len(audio_pkts) and (audio_pkts[ai][2] + audio_offset_ms < end_t or (last_group and ci == len(chunks) - 1)):
                a = audio_pkts[ai]
                if a[2] + audio_offset_ms - tc > 32000:
                    break
                blocks.append((2, a[2] + audio_offset_ms, True, bytes(m4a[a[0]:a[0] + a[1]])))
                ai += 1
            w.cluster(tc, blocks, cue=(ci == 0))
    # any audio left beyond the last video frame
    while ai < len(audio_pkts):
        tc = int(round(audio_pkts[ai][2] + audio_offset_ms))
        blocks = []
        while ai < len(audio_pkts) and audio_pkts[ai][2] + audio_offset_ms - tc < 30000:
            a = audio_pkts[ai]
            blocks.append((2, a[2] + audio_offset_ms, True, bytes(m4a[a[0]:a[0] + a[1]])))
            ai += 1
        w.cluster(tc, blocks, cue=False)
    w.close()


def make_compat(src, out_path, force_audio_track=None):
    """Create the simulator copy. Returns a small report dict."""
    work = tempfile.mkdtemp(prefix="nexus-compat-")
    try:
        low = src.lower()
        fh = open(src, "rb")
        mm = mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ)
        read = lambda pos, size: bytes(mm[pos:pos + size])
        if low.endswith((".mkv", ".webm")):
            info = mkv.probe(src)
            vt = next(t for t in info["tracks"] if t["type"] == "video")
            auds = [t for t in info["tracks"] if t["type"] == "audio"]
            at = None
            if force_audio_track:
                at = next((a for a in auds if a["number"] == force_audio_track), None)
            dolby = [a for a in auds if a["codec"].startswith(DOLBY_MKV)]
            at = at or choose_audio(dolby) or (auds[0] if auds else None)
            if not at:
                raise RuntimeError("no audio track to convert")
            tracks, scale, pk = mkv.packets(src, [vt["number"], at["number"]])
            vpk, apk = pk[vt["number"]], pk[at["number"]]
            ext = ".ec3" if at["codec"].startswith("A_EAC3") else ".ac3"
            es = os.path.join(work, "audio" + ext)
            with open(es, "wb") as o:
                if at["codec"].startswith("A_AAC"):            # (used for self-tests) wrap AAC in ADTS
                    asc = tracks[at["number"]].get("_private") or b"\x12\x10"
                    prof, ri, ch = (asc[0] >> 3), ((asc[0] & 7) << 1) | (asc[1] >> 7), (asc[1] >> 3) & 15
                    es = os.path.join(work, "audio.aac")
                    o.close()
                    with open(es, "wb") as o2:
                        for p in apk:
                            o2.write(_adts(ri, ch, prof, read(p[0], p[1])))
                else:
                    for p in apk:
                        o.write(read(p[0], p[1]))
            a_start = apk[0][2] if apk else 0.0
            video = {"codec": vt["codec"], "private": tracks[vt["number"]].get("_private") or b"",
                     "width": vt.get("width"), "height": vt.get("height"),
                     "frame_ns": tracks[vt["number"]].get("defaultDuration") or 0, "packets": vpk}
            duration_ms = info["duration"] * 1000 or (vpk[-1][2] if vpk else 0)
            title = info.get("title", "")
            src_audio = at["codecName"]
        else:
            trs = mp4_tracks(mm)
            vt = next(t for t in trs if t["kind"] == "vide")
            auds = [t for t in trs if t["kind"] == "soun"]
            at = next((a for a in auds if a.get("fourcc") in DOLBY_MP4), None) or (auds[0] if auds else None)
            if not at:
                raise RuntimeError("no audio track to convert")
            ext = ".ec3" if at.get("fourcc") == "ec-3" else ".ac3"
            es = os.path.join(work, "audio" + ext)
            if at.get("fourcc") == "mp4a":                    # self-test path
                asc = at.get("private") or b"\x12\x10"
                prof, ri, ch = (asc[0] >> 3), ((asc[0] & 7) << 1) | (asc[1] >> 7), (asc[1] >> 3) & 15
                es = os.path.join(work, "audio.aac")
                with open(es, "wb") as o:
                    for p in at["samples"]:
                        o.write(_adts(ri, ch, prof, read(p[0], p[1])))
            else:
                with open(es, "wb") as o:
                    for p in at["samples"]:
                        o.write(read(p[0], p[1]))
            vshift = min((s[2] for s in vt["samples"]), default=0)
            vpk = [(p[0], p[1], p[2] - vshift, p[3]) for p in vt["samples"]]
            a_start = max(0.0, (at["samples"][0][2] if at["samples"] else 0) - vshift)
            video = {"codec": "V_MPEG4/ISO/AVC", "private": vt.get("private", b""), "width": vt.get("width"),
                     "height": vt.get("height"), "frame_ns": int(vt.get("frame_dur", 0) * 1e9), "packets": vpk}
            duration_ms = max((p[2] for p in vpk), default=0) + vt.get("frame_dur", 0) * 1000
            title = ""
            src_audio = {"ac-3": "Dolby Digital (AC3)", "ec-3": "Dolby Digital Plus (E-AC3)"}.get(at.get("fourcc"), at.get("fourcc"))

        m4a_path = os.path.join(work, "audio.m4a")
        _decode_to_aac(es, m4a_path)
        with open(m4a_path, "rb") as fa, mmap.mmap(fa.fileno(), 0, access=mmap.ACCESS_READ) as am:
            aac = next(t for t in mp4_tracks(am) if t["kind"] == "soun")
            aac["mm"] = am
            tmp_out = out_path + ".part"
            _write_compat(read, video, aac["samples"], aac, a_start, tmp_out, title, duration_ms)
            os.replace(tmp_out, out_path)
        mm.close()
        fh.close()
        return {"ok": True, "out": out_path, "sourceAudio": src_audio,
                "track": {"language": at.get("language", "") if isinstance(at, dict) else "", "name": at.get("name", "") if isinstance(at, dict) else ""}, "videoFrames": len(video["packets"]),
                "audioFrames": len(aac["samples"])}
    finally:
        shutil.rmtree(work, ignore_errors=True)


# ---------------------------------------------------------------- background jobs
class CompatJobs:
    def __init__(self, on_done):
        self.jobs = {}
        self.lock = threading.Lock()
        self.on_done = on_done

    @staticmethod
    def out_path_for(src):
        base, _ = os.path.splitext(src)
        return base + ".sim.mkv"

    def status(self, src):
        with self.lock:
            j = self.jobs.get(src)
        if j:
            return dict(j)
        out = self.out_path_for(src)
        return {"state": "done", "out": out} if os.path.exists(out) else {"state": "none"}

    def start(self, src, force_audio_track=None):
        with self.lock:
            if self.jobs.get(src, {}).get("state") == "running":
                return
            self.jobs[src] = {"state": "running", "out": self.out_path_for(src)}

        def run():
            try:
                rep = make_compat(src, self.out_path_for(src), force_audio_track)
                with self.lock:
                    self.jobs[src] = dict(rep, state="done")
                self.on_done(src, self.out_path_for(src))
            except Exception as e:  # noqa: BLE001
                with self.lock:
                    self.jobs[src] = {"state": "error", "error": str(e)}
                print(f"[compat] {src}: {e}")
        threading.Thread(target=run, daemon=True).start()
