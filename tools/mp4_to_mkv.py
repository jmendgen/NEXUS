#!/usr/bin/env python3
"""Remux an H.264/AAC MP4 into Matroska (.mkv) without re-encoding — standard library only.

  python3 tools/mp4_to_mkv.py in.mp4 out.mkv [--srt subs.srt:eng:English] [--srt subs.es.srt:spa:Español]

Video and audio packets are copied as-is (MP4 'avc1' samples are already length-prefixed
NAL units, exactly what Matroska's V_MPEG4/ISO/AVC expects). SRT files are embedded as
S_TEXT/UTF8 tracks. A SeekHead and Cues index are written so players can seek.
"""
import argparse
import re
import struct

# ------------------------------------------------------------------ MP4 reading
def boxes(d, start, end):
    i = start
    while i + 8 <= end:
        size, typ = struct.unpack(">I4s", d[i:i + 8])
        hdr = 8
        if size == 1:
            size = struct.unpack(">Q", d[i + 8:i + 16])[0]
            hdr = 16
        elif size == 0:
            size = end - i
        yield typ.decode("latin-1"), i + hdr, i + size
        i += size


def find(d, start, end, path):
    for typ, s, e in boxes(d, start, end):
        if typ == path[0]:
            return (s, e) if len(path) == 1 else find(d, s, e, path[1:])
    return None


def desc_len(d, i):
    n = 0
    for _ in range(4):
        b = d[i]
        i += 1
        n = (n << 7) | (b & 0x7F)
        if not b & 0x80:
            break
    return n, i


def esds_asc(d, s, e):
    i = s + 4                                     # version/flags
    while i < e:
        tag = d[i]
        n, i = desc_len(d, i + 1)
        if tag == 0x03:
            flags = d[i + 2]
            i += 3
            if flags & 0x80: i += 2
            if flags & 0x40: i += 1 + d[i]
            if flags & 0x20: i += 2
        elif tag == 0x04:
            i += 13
        elif tag == 0x05:
            return d[i:i + n]
        else:
            i += n
    return b""


def read_track(d, ts, te):
    mdia = find(d, ts, te, ["mdia"])
    mdhd = find(d, *mdia, ["mdhd"])
    v = d[mdhd[0]]
    timescale = struct.unpack(">I", d[mdhd[0] + (20 if v == 1 else 12):][:4])[0]
    hdlr = find(d, *mdia, ["hdlr"])
    kind = d[hdlr[0] + 8:hdlr[0] + 12].decode()
    stbl = find(d, *mdia, ["minf", "stbl"])
    tr = {"kind": kind, "timescale": timescale}
    stsd = find(d, *stbl, ["stsd"])
    for typ, s, e in boxes(d, stsd[0] + 8, stsd[1]):
        tr["fourcc"] = typ
        if typ in ("avc1", "avc3"):
            tr["width"], tr["height"] = struct.unpack(">HH", d[s + 24:s + 28])
            avcc = find(d, s + 78, e, ["avcC"])
            tr["private"] = d[avcc[0]:avcc[1]]
        elif typ == "mp4a":
            tr["channels"] = struct.unpack(">H", d[s + 16:s + 18])[0]
            tr["rate"] = struct.unpack(">I", d[s + 24:s + 28])[0] >> 16
            esds = find(d, s + 28, e, ["esds"])
            tr["private"] = esds_asc(d, *esds)
        break

    def table(name, fmt, count_off=4):
        b = find(d, *stbl, [name])
        if not b:
            return None
        n = struct.unpack(">I", d[b[0] + count_off:b[0] + count_off + 4])[0]
        sz = struct.calcsize(fmt)
        base = b[0] + count_off + 4
        return [struct.unpack(fmt, d[base + k * sz:base + (k + 1) * sz]) for k in range(n)], d[b[0]]

    stts, _ = table("stts", ">II")
    ctts = table("ctts", ">II")
    ctts_v = ctts[1] if ctts else 0
    stsc, _ = table("stsc", ">III")
    stss = table("stss", ">I")
    stco = table("stco", ">I") or table("co64", ">Q")
    stsz_b = find(d, *stbl, ["stsz"])
    fixed, count = struct.unpack(">II", d[stsz_b[0] + 4:stsz_b[0] + 12])
    sizes = [fixed] * count if fixed else list(struct.unpack(f">{count}I", d[stsz_b[0] + 12:stsz_b[0] + 12 + 4 * count]))

    # sample offsets from chunk tables
    chunks = [c[0] for c in stco[0]]
    offsets, si = [], 0
    for ci, off in enumerate(chunks, 1):
        per = next(r[1] for r in reversed(stsc) if r[0] <= ci)
        for _ in range(per):
            if si >= count:
                break
            offsets.append(off)
            off += sizes[si]
            si += 1
    # timestamps
    dts, t = [], 0
    for n, delta in stts:
        for _ in range(n):
            dts.append(t)
            t += delta
    cto = [0] * count
    if ctts:
        k = 0
        for n, o in ctts[0]:
            if ctts_v == 1 and o >= 0x80000000:
                o -= 1 << 32
            for _ in range(n):
                cto[k] = o
                k += 1
    sync = {x[0] - 1 for x in stss[0]} if stss else set(range(count))
    tr["samples"] = [{"off": offsets[i], "size": sizes[i], "dts": dts[i], "pts": dts[i] + cto[i], "key": i in sync}
                     for i in range(count)]
    return tr


def read_mp4(path):
    d = open(path, "rb").read()
    moov = find(d, 0, len(d), ["moov"])
    tracks = [read_track(d, s, e) for typ, s, e in boxes(d, *moov) if typ == "trak"]
    return d, tracks


# ------------------------------------------------------------------ EBML writing
def eid(i):
    return i.to_bytes((i.bit_length() + 7) // 8, "big")


def el(i, payload):
    return eid(i) + (0x01 << 56 | len(payload)).to_bytes(8, "big") + payload


def u(i, n, width=None):
    return el(i, n.to_bytes(width or max(1, (n.bit_length() + 7) // 8), "big"))


def fl(i, x):
    return el(i, struct.pack(">d", x))


def st(i, s):
    return el(i, s.encode("utf-8"))


def block_payload(track, rel, flags, data):
    return bytes([0x80 | track]) + struct.pack(">hB", rel, flags) + data


def parse_srt(text):
    cues = []
    for block in re.split(r"\n\s*\n", text.replace("\r\n", "\n").strip()):
        lines = block.split("\n")
        for k, line in enumerate(lines):
            m = re.match(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", line.strip())
            if m:
                g = [int(x) for x in m.groups()]
                s = ((g[0] * 60 + g[1]) * 60 + g[2]) * 1000 + g[3]
                e = ((g[4] * 60 + g[5]) * 60 + g[6]) * 1000 + g[7]
                cues.append((s, e, "\n".join(lines[k + 1:]).strip()))
                break
    return cues


def write_mkv(mp4, out, subs, title=""):
    d, tracks = read_mp4(mp4)
    video = next(t for t in tracks if t["kind"] == "vide")
    audio = next((t for t in tracks if t["kind"] == "soun"), None)

    def ms(t, x):
        return x * 1000.0 / t["timescale"]

    vshift = min(s["pts"] for s in video["samples"])
    vs = [dict(s, t=ms(video, s["pts"] - vshift), dt=ms(video, s["dts"])) for s in video["samples"]]
    as_ = [dict(s, t=ms(audio, s["pts"]), dt=ms(audio, s["dts"])) for s in audio["samples"]] if audio else []
    duration = max(vs[-1]["t"] + 1000.0 * (video["samples"][1]["dts"] - video["samples"][0]["dts"]) / video["timescale"],
                   as_[-1]["t"] if as_ else 0)

    # ---- Tracks
    entries = [el(0xAE, u(0xD7, 1) + u(0x73C5, 1) + u(0x83, 1) + u(0x9C, 0) + st(0x86, "V_MPEG4/ISO/AVC") +
                  el(0x63A2, video["private"]) + st(0x22B59C, "und") +
                  u(0x23E383, int(1e9 * (video["samples"][1]["dts"] - video["samples"][0]["dts"]) / video["timescale"])) +
                  el(0xE0, u(0xB0, video["width"]) + u(0xBA, video["height"])))]
    if audio:
        entries.append(el(0xAE, u(0xD7, 2) + u(0x73C5, 2) + u(0x83, 2) + u(0x9C, 0) + st(0x86, "A_AAC") +
                          el(0x63A2, audio["private"]) + st(0x22B59C, "und") +
                          el(0xE1, fl(0xB5, float(audio["rate"])) + u(0x9F, audio["channels"]))))
    sub_tracks = []
    for k, (path, lang, name) in enumerate(subs):
        num = 3 + k
        entries.append(el(0xAE, u(0xD7, num) + u(0x73C5, num) + u(0x83, 17) + u(0x9C, 0) + st(0x86, "S_TEXT/UTF8") +
                          st(0x22B59C, lang) + st(0x536E, name) + u(0x88, 1 if k == 0 else 0)))
        sub_tracks.append((num, parse_srt(open(path, encoding="utf-8-sig").read())))
    tracks_el = el(0x1654AE6B, b"".join(entries))
    info_el = el(0x1549A966, u(0x2AD7B1, 1_000_000) + fl(0x4489, duration) + st(0x4D80, "nexus-mp4_to_mkv") +
                 st(0x5741, "nexus-mp4_to_mkv") + (st(0x7BA9, title) if title else b""))

    # ---- Clusters: one per video keyframe (decode order), audio + subtitles interleaved by time
    keys = [i for i, s in enumerate(vs) if s["key"]] + [len(vs)]
    clusters, cue_times, ai = [], [], 0
    sub_cursor = {num: 0 for num, _ in sub_tracks}
    for g in range(len(keys) - 1):
        gop = vs[keys[g]:keys[g + 1]]
        tc = int(round(gop[0]["t"]))
        end_t = vs[keys[g + 1]]["dt"] if keys[g + 1] < len(vs) else float("inf")
        items = [(s["dt"], 1, s) for s in gop]
        while ai < len(as_) and (as_[ai]["t"] < end_t or g == len(keys) - 2):
            items.append((as_[ai]["t"], 2, as_[ai]))
            ai += 1
        items.sort(key=lambda x: (x[0], x[1]))
        body = u(0xE7, tc)
        for _, tn, s in items:
            data = d[s["off"]:s["off"] + s["size"]]
            body += el(0xA3, block_payload(tn, int(round(s["t"])) - tc, 0x80 if (tn == 2 or s["key"]) else 0, data))
        for num, cues in sub_tracks:
            while sub_cursor[num] < len(cues) and (cues[sub_cursor[num]][0] < end_t or g == len(keys) - 2):
                s0, e0, text = cues[sub_cursor[num]]
                body += el(0xA0, el(0xA1, block_payload(num, s0 - tc, 0, text.encode("utf-8"))) + u(0x9B, e0 - s0))
                sub_cursor[num] += 1
        clusters.append(el(0x1F43B675, body))
        cue_times.append(tc)

    def cues_el(positions):
        return el(0x1C53BB6B, b"".join(
            el(0xBB, u(0xB3, t) + el(0xB7, u(0xF7, 1) + u(0xF1, p, 8))) for t, p in zip(cue_times, positions)))

    def seekhead(pos_info, pos_tracks, pos_cues):
        return el(0x114D9B74, b"".join(el(0x4DBB, el(0x53AB, eid(i)) + u(0x53AC, p, 8))
                                        for i, p in ((0x1549A966, pos_info), (0x1654AE6B, pos_tracks), (0x1C53BB6B, pos_cues))))

    sh_len = len(seekhead(0, 0, 0))
    cues_len = len(cues_el([0] * len(clusters)))
    pos_info = sh_len
    pos_tracks = pos_info + len(info_el)
    pos_cues = pos_tracks + len(tracks_el)
    first_cluster = pos_cues + cues_len
    positions, p = [], first_cluster
    for c in clusters:
        positions.append(p)
        p += len(c)
    segment_body = seekhead(pos_info, pos_tracks, pos_cues) + info_el + tracks_el + cues_el(positions) + b"".join(clusters)
    ebml = el(0x1A45DFA3, u(0x4286, 1) + u(0x42F7, 1) + u(0x42F2, 4) + u(0x42F3, 8) + st(0x4282, "matroska") +
              u(0x4287, 4) + u(0x4285, 2))
    with open(out, "wb") as f:
        f.write(ebml + el(0x18538067, segment_body))
    return {"video": len(vs), "audio": len(as_), "clusters": len(clusters), "subs": [len(c) for _, c in sub_tracks],
            "duration": round(duration / 1000, 2)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mp4")
    ap.add_argument("mkv")
    ap.add_argument("--srt", action="append", default=[], help="file.srt:lang:Name (repeatable)")
    ap.add_argument("--title", default="")
    a = ap.parse_args()
    subs = []
    for spec in a.srt:
        parts = spec.split(":")
        subs.append((parts[0], parts[1] if len(parts) > 1 else "und", parts[2] if len(parts) > 2 else "Subtitles"))
    print(write_mkv(a.mp4, a.mkv, subs, a.title))
