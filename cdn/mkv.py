"""Minimal Matroska (MKV/WebM) reader for the NEXUS CDN — standard library only.

probe(path)               -> container info: duration, tracks (codec, language, size), warnings
extract_text_subs(path)   -> {track_number: [ {s, e, t}, ... ]} for text subtitle tracks
                             (S_TEXT/UTF8 = SRT, S_TEXT/ASS|SSA, S_TEXT/WEBVTT)

Only element headers are read while scanning clusters; video/audio payloads are skipped
with seek(), so even multi-GB files are scanned quickly.
"""
import os
import re
import struct

# element IDs
EBML, DOCTYPE = 0x1A45DFA3, 0x4282
SEGMENT, SEEKHEAD, INFO, TRACKS, CLUSTER, CUES = 0x18538067, 0x114D9B74, 0x1549A966, 0x1654AE6B, 0x1F43B675, 0x1C53BB6B
TIMECODESCALE, DURATION, TITLE = 0x2AD7B1, 0x4489, 0x7BA9
TRACKENTRY, TRACKNUMBER, TRACKTYPE, CODECID, LANGUAGE, LANGUAGE_IETF, NAME, DEFAULTDURATION = \
    0xAE, 0xD7, 0x83, 0x86, 0x22B59C, 0x22B59D, 0x536E, 0x23E383
FLAGDEFAULT, FLAGFORCED = 0x88, 0x55AA
VIDEO, PIXELWIDTH, PIXELHEIGHT, AUDIO, CHANNELS = 0xE0, 0xB0, 0xBA, 0xE1, 0x9F
TIMECODE, SIMPLEBLOCK, BLOCKGROUP, BLOCK, BLOCKDURATION = 0xE7, 0xA3, 0xA0, 0xA1, 0x9B
CODECPRIVATE, REFERENCEBLOCK, SAMPLINGFREQ = 0x63A2, 0xFB, 0xB5

MASTERS = {SEGMENT, SEEKHEAD, INFO, TRACKS, TRACKENTRY, VIDEO, AUDIO, CLUSTER, BLOCKGROUP}
TYPES = {1: "video", 2: "audio", 17: "subtitle"}

# Compatibility tables (CodecID prefixes)
ROKU_VIDEO = ("V_MPEG4/ISO/AVC", "V_MPEGH/ISO/HEVC", "V_VP9", "V_AV1")
ROKU_AUDIO = ("A_AAC", "A_AC3", "A_EAC3", "A_MPEG/L3", "A_MPEG/L2", "A_FLAC", "A_PCM", "A_OPUS", "A_ALAC")
SIM_VIDEO = ("V_MPEG4/ISO/AVC", "V_VP8", "V_VP9", "V_AV1")
SIM_AUDIO = ("A_AAC", "A_MPEG/L3", "A_OPUS", "A_VORBIS", "A_FLAC")
TEXT_SUBS = ("S_TEXT/UTF8", "S_TEXT/ASCII", "S_TEXT/ASS", "S_TEXT/SSA", "S_TEXT/WEBVTT", "D_WEBVTT/SUBTITLES")

CODEC_NAMES = {
    "V_MPEG4/ISO/AVC": "H.264", "V_MPEGH/ISO/HEVC": "HEVC (H.265)", "V_VP8": "VP8", "V_VP9": "VP9", "V_AV1": "AV1",
    "V_MPEG4/ISO/ASP": "MPEG-4 ASP (Xvid/DivX)", "V_MPEG2": "MPEG-2", "V_MS/VFW/FOURCC": "VfW (legacy)",
    "A_AAC": "AAC", "A_AC3": "Dolby Digital (AC3)", "A_EAC3": "Dolby Digital Plus (E-AC3)", "A_DTS": "DTS",
    "A_TRUEHD": "Dolby TrueHD", "A_MPEG/L3": "MP3", "A_FLAC": "FLAC", "A_OPUS": "Opus", "A_VORBIS": "Vorbis",
    "S_TEXT/UTF8": "SRT", "S_TEXT/ASS": "ASS", "S_TEXT/SSA": "SSA", "S_TEXT/WEBVTT": "WebVTT",
    "S_HDMV/PGS": "PGS (image)", "S_VOBSUB": "VobSub (image)", "S_DVBSUB": "DVB (image)",
}

LANG_NAMES = {"eng": "English", "en": "English", "spa": "Español", "es": "Español", "fre": "Français", "fra": "Français",
              "fr": "Français", "ger": "Deutsch", "deu": "Deutsch", "de": "Deutsch", "ita": "Italiano", "it": "Italiano",
              "por": "Português", "pt": "Português", "dut": "Nederlands", "nld": "Nederlands", "nl": "Nederlands",
              "jpn": "日本語", "ja": "日本語", "chi": "中文", "zho": "中文", "zh": "中文", "kor": "한국어", "ko": "한국어",
              "rus": "Русский", "ru": "Русский", "swe": "Svenska", "sv": "Svenska", "pol": "Polski", "pl": "Polski"}


def _vint(f, keep_marker):
    b = f.read(1)
    if not b:
        raise EOFError
    first = b[0]
    length, mask = 1, 0x80
    while length <= 8 and not first & mask:
        length += 1
        mask >>= 1
    if length > 8:
        raise ValueError("bad EBML vint")
    rest = f.read(length - 1)
    if len(rest) != length - 1:
        raise EOFError
    value = first if keep_marker else first & (mask - 1)
    all_ones = (value == mask - 1) and all(x == 0xFF for x in rest) and not keep_marker
    for x in rest:
        value = (value << 8) | x
    return value, length, all_ones


def _header(f):
    eid, _, _ = _vint(f, True)
    size, _, unknown = _vint(f, False)
    return eid, (None if unknown else size)


def _uint(data):
    return int.from_bytes(data, "big") if data else 0


def _float(data):
    return struct.unpack(">f", data)[0] if len(data) == 4 else struct.unpack(">d", data)[0] if len(data) == 8 else 0.0


def _str(data):
    return data.split(b"\0", 1)[0].decode("utf-8", "replace")


def _children(f, end):
    """Yield (id, size, data_start) for child elements until `end` (None = EOF)."""
    while end is None or f.tell() < end:
        start = f.tell()
        try:
            eid, size = _header(f)
        except (EOFError, ValueError):
            return
        data_start = f.tell()
        yield eid, size, data_start
        if size is None:          # unknown-size element: only masters can be; caller descends
            continue
        if f.tell() == data_start:
            f.seek(data_start + size)
        if start == f.tell():
            return


def _read_tracks(f, end):
    tracks = []
    for eid, size, pos in _children(f, end):
        if eid != TRACKENTRY:
            continue
        t = {"number": 0, "type": "", "codec": "", "language": "eng", "name": "", "default": True, "forced": False}
        for cid, csize, cpos in _children(f, pos + size):
            if cid in (VIDEO, AUDIO):
                for gid, gsize, _ in _children(f, cpos + csize):
                    raw = f.read(gsize)
                    if gid == SAMPLINGFREQ:
                        t["rate"] = _float(raw)
                        continue
                    v = _uint(raw)
                    if gid == PIXELWIDTH:
                        t["width"] = v
                    elif gid == PIXELHEIGHT:
                        t["height"] = v
                    elif gid == CHANNELS:
                        t["channels"] = v
                continue
            data = f.read(csize)
            if cid == TRACKNUMBER:
                t["number"] = _uint(data)
            elif cid == TRACKTYPE:
                t["type"] = TYPES.get(_uint(data), "other")
            elif cid == CODECID:
                t["codec"] = _str(data)
            elif cid == LANGUAGE:
                t["language"] = _str(data)
            elif cid == LANGUAGE_IETF:
                t["language"] = _str(data)
            elif cid == NAME:
                t["name"] = _str(data)
            elif cid == FLAGDEFAULT:
                t["default"] = bool(_uint(data))
            elif cid == FLAGFORCED:
                t["forced"] = bool(_uint(data))
            elif cid == DEFAULTDURATION:
                t["defaultDuration"] = _uint(data)
            elif cid == CODECPRIVATE:
                t["_private"] = data
        t["codecName"] = CODEC_NAMES.get(t["codec"], t["codec"])
        tracks.append(t)
    return tracks


def _segment(f):
    """Position f inside the Segment; return (segment_data_start, segment_end, doctype)."""
    f.seek(0)
    eid, size = _header(f)
    if eid != EBML:
        raise ValueError("not a Matroska/WebM file")
    doctype = "matroska"
    for cid, csize, _ in _children(f, f.tell() + size):
        data = f.read(csize)
        if cid == DOCTYPE:
            doctype = _str(data)
    while True:
        eid, size = _header(f)
        if eid == SEGMENT:
            start = f.tell()
            return start, (None if size is None else start + size), doctype
        f.seek(f.tell() + (size or 0))


def probe(path):
    info = {"container": "mkv", "doctype": "", "duration": 0.0, "title": "", "tracks": [], "warnings": []}
    with open(path, "rb") as f:
        seg_start, seg_end, info["doctype"] = _segment(f)
        scale = 1_000_000
        dur = 0.0
        for eid, size, pos in _children(f, seg_end):
            if size is None:
                break                                      # unknown-size cluster: header info is done
            if eid == INFO:
                for cid, csize, _ in _children(f, pos + size):
                    data = f.read(csize)
                    if cid == TIMECODESCALE:
                        scale = _uint(data)
                    elif cid == DURATION:
                        dur = _float(data)
                    elif cid == TITLE:
                        info["title"] = _str(data)
            elif eid == TRACKS:
                info["tracks"] = _read_tracks(f, pos + size)
            elif eid == CLUSTER and info["tracks"]:
                break
        info["duration"] = round(dur * scale / 1e9, 3)
    for t in info["tracks"]:
        t.pop("_private", None)                 # binary, not for JSON
    info["warnings"] = compatibility(info["tracks"])
    v = next((t for t in info["tracks"] if t["type"] == "video"), None)
    if v and v.get("height"):
        info["resolution"] = f"{v['height']}p" if v["height"] in (480, 576, 720, 1080, 1440, 2160) else f"{v.get('width')}x{v['height']}"
    return info


def compatibility(tracks):
    w = []
    vids = [t for t in tracks if t["type"] == "video"]
    auds = [t for t in tracks if t["type"] == "audio"]
    if not vids:
        w.append("No video track found.")
    for t in vids:
        if not t["codec"].startswith(ROKU_VIDEO):
            w.append(f"Video codec {t['codecName']} is not supported by Roku. Re-encode to H.264 or HEVC.")
        elif not t["codec"].startswith(SIM_VIDEO):
            w.append(f"Video codec {t['codecName']} plays on Roku but not in BrightScript Simulator (use H.264 to test there).")
        if t["codec"].startswith("V_AV1"):
            w.append("AV1 only plays on newer Roku models.")
    if auds:
        if not any(a["codec"].startswith(ROKU_AUDIO) for a in auds):
            w.append("No Roku-compatible audio track (Roku plays AAC, AC3, E-AC3, MP3, FLAC). DTS/TrueHD only pass through to a receiver.")
        elif not any(a["codec"].startswith(SIM_AUDIO) for a in auds):
            if any(a["codec"].startswith(("A_AC3", "A_EAC3")) for a in auds):
                w.append("Audio is Dolby Digital (" + ", ".join(a["codecName"] for a in auds) + "): plays on Roku; NEXUS makes an AAC simulator copy automatically.")
            else:
                w.append("Audio (" + ", ".join(a["codecName"] for a in auds) + ") will be silent in BrightScript Simulator; it plays on Roku.")
    for t in tracks:
        if t["type"] == "subtitle" and not t["codec"].startswith(TEXT_SUBS):
            w.append(f"Subtitle track '{t['name'] or t['language']}' is {t['codecName']} and can't be converted; only text subtitles (SRT/ASS/WebVTT) can be shown.")
    return w


_ASS_TAGS = re.compile(r"\{[^}]*\}")


def _sub_text(codec, payload):
    text = payload.decode("utf-8", "replace").replace("\r\n", "\n").strip("\0").strip()
    if codec.startswith(("S_TEXT/ASS", "S_TEXT/SSA")):
        # ReadOrder, Layer, Style, Name, MarginL, MarginR, MarginV, Effect, Text
        parts = text.split(",", 8)
        text = parts[-1] if len(parts) == 9 else text
        text = _ASS_TAGS.sub("", text).replace("\\N", "\n").replace("\\n", "\n").replace("\\h", " ")
    text = re.sub(r"<[^>]+>", "", text)
    return text.strip()


def extract_text_subs(path):
    """Return {track_number: {"track": info, "cues": [...]}} for every text subtitle track."""
    with open(path, "rb") as f:
        seg_start, seg_end, _ = _segment(f)
        tracks, scale = {}, 1_000_000
        for eid, size, pos in _children(f, seg_end):
            if eid == INFO and size is not None:
                for cid, csize, _ in _children(f, pos + size):
                    data = f.read(csize)
                    if cid == TIMECODESCALE:
                        scale = _uint(data)
            elif eid == TRACKS and size is not None:
                for t in _read_tracks(f, pos + size):
                    if t["type"] == "subtitle" and t["codec"].startswith(TEXT_SUBS):
                        tracks[t["number"]] = {"track": t, "cues": []}
            elif eid == CLUSTER:
                if not tracks:
                    break
                nxt = (pos, size)
                while nxt is not None:               # iterative: no recursion limit on long recordings
                    p, sz = nxt
                    nxt = _scan_cluster(f, p, sz, seg_end, tracks, scale)
                    if nxt is None and sz is not None:
                        f.seek(p + sz)
                if size is None:
                    break
    for t in tracks.values():
        cues = sorted(t["cues"], key=lambda c: c["s"])
        for i, c in enumerate(cues):            # blocks without a duration last until the next cue (max 6 s)
            if c["e"] is None:
                nxt = cues[i + 1]["s"] if i + 1 < len(cues) else c["s"] + 4
                c["e"] = round(min(nxt, c["s"] + 6), 3)
        t["cues"] = [c for c in cues if c["t"]]
    return tracks


def _scan_cluster(f, pos, size, seg_end, tracks, scale):
    end = None if size is None else pos + size
    cluster_tc = 0
    for eid, csize, cpos in _children(f, end):
        if eid == CLUSTER:                           # next cluster after an unknown-size cluster
            return cpos, csize
        if csize is None:
            return None
        if eid == TIMECODE:
            cluster_tc = _uint(f.read(csize))
        elif eid in (SIMPLEBLOCK, BLOCKGROUP):
            block_pos, block_size, duration = cpos, csize, None
            if eid == BLOCKGROUP:
                block_pos = None
                for gid, gsize, gpos in _children(f, cpos + csize):
                    if gid == BLOCK:
                        block_pos, block_size = gpos, gsize
                        f.seek(gpos + gsize)
                    elif gid == BLOCKDURATION:
                        duration = _uint(f.read(gsize))
                if block_pos is None:
                    continue
            f.seek(block_pos)
            track, tlen, _ = _vint(f, False)
            if track in tracks:
                rel = struct.unpack(">h", f.read(2))[0]
                f.read(1)  # flags (text subtitles never use lacing)
                payload = f.read(block_size - tlen - 3)
                start = (cluster_tc + rel) * scale / 1e9
                stop = None
                if duration is not None:
                    stop = start + duration * scale / 1e9
                elif tracks[track]["track"].get("defaultDuration"):
                    stop = start + tracks[track]["track"]["defaultDuration"] / 1e9
                text = _sub_text(tracks[track]["track"]["codec"], payload)
                tracks[track]["cues"].append({"s": round(start, 3), "e": None if stop is None else round(stop, 3), "t": text})
            f.seek(cpos + csize)
    return None


def to_srt(cues):
    def ts(x):
        ms = int(round(x * 1000))
        return f"{ms // 3600000:02d}:{ms % 3600000 // 60000:02d}:{ms % 60000 // 1000:02d},{ms % 1000:03d}"
    return "\n".join(f"{i}\n{ts(c['s'])} --> {ts(c['e'])}\n{c['t']}\n" for i, c in enumerate(cues, 1))


def language_label(track):
    lang = (track.get("language") or "").lower()
    base = LANG_NAMES.get(lang) or LANG_NAMES.get(lang.split("-")[0]) or (lang.upper() if lang and lang != "und" else "Subtitles")
    if track.get("name") and track["name"].lower() not in base.lower():
        return f"{base} ({track['name']})"
    return base + (" (forced)" if track.get("forced") else "")


def extract_to_srt_files(path, out_dir, rel_prefix):
    """Write each text subtitle track to out_dir; return subtitle entries for the catalog."""
    base = os.path.splitext(os.path.basename(path))[0]
    out = []
    for num, t in sorted(extract_text_subs(path).items()):
        if not t["cues"]:
            continue
        lang = (t["track"].get("language") or "und").split("-")[0]
        name = f"{base}.{lang}.{num}.srt"
        with open(os.path.join(out_dir, name), "w", encoding="utf-8") as fh:
            fh.write(to_srt(t["cues"]))
        out.append({"label": language_label(t["track"]), "language": lang, "file": f"{rel_prefix}/{name}",
                    "cues": len(t["cues"]), "embedded": True})
    return out


# ---------------------------------------------------------------- packet demux (for remuxing)
def _lace_sizes(f, flags, total):
    """Read a block's lacing header; return the list of frame sizes (bytes)."""
    lacing = (flags >> 1) & 3
    if lacing == 0:
        return [total]
    start = f.tell()
    count = f.read(1)[0] + 1
    if lacing == 2:                                    # fixed-size lacing
        hdr = f.tell() - start
        return [(total - hdr) // count] * count
    sizes = []
    if lacing == 1:                                    # Xiph lacing
        for _ in range(count - 1):
            n = 0
            while True:
                b = f.read(1)[0]
                n += b
                if b != 255:
                    break
            sizes.append(n)
    else:                                              # EBML lacing
        first, _, _ = _vint(f, False)
        sizes.append(first)
        for _ in range(count - 2):
            raw, ln, _ = _vint(f, False)
            sizes.append(sizes[-1] + raw - ((1 << (7 * ln - 1)) - 1))
    hdr = f.tell() - start
    sizes.append(total - hdr - sum(sizes))
    return sizes


def packets(path, wanted):
    """Index the frames of the given track numbers without loading payloads.
    Returns (tracks_info, {track: [(file_pos, size, time_ms, keyframe), ...]})."""
    out = {n: [] for n in wanted}
    with open(path, "rb") as f:
        seg_start, seg_end, _ = _segment(f)
        scale, tracks = 1_000_000, {}
        for eid, size, pos in _children(f, seg_end):
            if eid == INFO and size is not None:
                for cid, csize, _ in _children(f, pos + size):
                    data = f.read(csize)
                    if cid == TIMECODESCALE:
                        scale = _uint(data)
            elif eid == TRACKS and size is not None:
                tracks = {t["number"]: t for t in _read_tracks(f, pos + size)}
            elif eid == CLUSTER:
                end = None if size is None else pos + size
                tc = 0
                for cid, csize, cpos in _children(f, end):
                    if cid == CLUSTER:                 # unknown-size cluster followed by the next one
                        end = None if csize is None else cpos + csize
                        tc = 0
                        continue
                    if csize is None:
                        break
                    if cid == TIMECODE:
                        tc = _uint(f.read(csize))
                    elif cid in (SIMPLEBLOCK, BLOCKGROUP):
                        bpos, bsize, key = cpos, csize, None
                        if cid == BLOCKGROUP:
                            bpos, key = None, True
                            for gid, gsize, gpos in _children(f, cpos + csize):
                                if gid == BLOCK:
                                    bpos, bsize = gpos, gsize
                                elif gid == REFERENCEBLOCK:
                                    key = False
                            if bpos is None:
                                f.seek(cpos + csize)
                                continue
                        f.seek(bpos)
                        track, tlen, _ = _vint(f, False)
                        if track in out:
                            rel = struct.unpack(">h", f.read(2))[0]
                            flags = f.read(1)[0]
                            if key is None:
                                key = bool(flags & 0x80)
                            sizes = _lace_sizes(f, flags, bsize - tlen - 3)
                            p = f.tell()
                            t_ms = (tc + rel) * scale / 1e6
                            step = (tracks.get(track, {}).get("defaultDuration") or 0) / 1e6
                            for k, sz in enumerate(sizes):
                                out[track].append((p, sz, t_ms + k * step, key))
                                p += sz
                        f.seek(cpos + csize)
                if size is None:
                    break
                f.seek(pos + size)
    return tracks, scale, out
