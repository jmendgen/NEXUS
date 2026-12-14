"""Live-edge playlists for ARD Live (and other live HLS channels in Nexus TV).

ARD's live playlists keep a two-hour DVR window. The BrightScript Simulator starts such a playlist at the live
edge, but a real Roku starts at the OLDEST segment, two hours back, so the same channel showed different
programmes on the two. Seeking forward after start showed the old programme first and then jumped.

The CDN therefore relays only the playlists, cut to the last ~30 seconds, so every player can only join live:
  master.m3u8  variant, audio and subtitle playlist links point back to the CDN; I-frame playlists are dropped
  pl.m3u8      the media playlist with only its newest segments; MEDIA-SEQUENCE and DISCONTINUITY-SEQUENCE are
               moved on, the latest KEY / MAP is kept, and segment links are made absolute
The video and audio segments still come straight from ARD (NEXUS never copies them).

Relay links carry a signature (HMAC of the ARD link), so the relay only fetches links it wrote itself.
"""
import hashlib
import hmac
import os
import re
import threading
import time
import urllib.parse

KEEP_SECONDS = 30.0         # newest media kept in each media playlist
MIN_SEGMENTS = 4            # never fewer (a Roku wants about three target durations ahead of its start point)
CACHE_SECONDS = 1.0         # one fetch from ARD serves every request for the same playlist within a second

_SECRET = os.urandom(16)
_cache = {}                 # ARD link -> (fetched at, final link, text)
_lock = threading.Lock()

# tags that describe the whole playlist; everything else before a link belongs to that segment
HEADER_TAGS = ("#EXTM3U", "#EXT-X-VERSION", "#EXT-X-TARGETDURATION", "#EXT-X-MEDIA-SEQUENCE",
               "#EXT-X-DISCONTINUITY-SEQUENCE", "#EXT-X-INDEPENDENT-SEGMENTS", "#EXT-X-ALLOW-CACHE",
               "#EXT-X-PLAYLIST-TYPE", "#EXT-X-SERVER-CONTROL", "#EXT-X-PART-INF", "#EXT-X-START")
URI_ATTR = re.compile(r'URI="([^"]+)"')


def sign(url):
    return hmac.new(_SECRET, url.encode("utf-8"), hashlib.sha256).hexdigest()[:20]


def signed_ok(url, sig):
    return bool(url) and bool(sig) and hmac.compare_digest(sign(url), sig)


def _fetch(url, https_get):
    now = time.time()
    with _lock:
        hit = _cache.get(url)
        if hit and now - hit[0] < CACHE_SECONDS:
            return hit[1], hit[2]
    r = https_get(url, timeout=6, headers={"Accept": "application/vnd.apple.mpegurl, */*"})
    final, text = r.geturl(), r.read().decode("utf-8", "replace")
    if not text.lstrip().startswith("#EXTM3U"):
        raise ValueError("not an HLS playlist")
    with _lock:
        if len(_cache) > 400:
            _cache.clear()
        _cache[url] = (now, final, text)
    return final, text


def relay_link(base, cid, url):
    return f"{base}/api/nexustv/live/{urllib.parse.quote(cid)}/pl.m3u8?" + urllib.parse.urlencode({"u": url, "s": sign(url)})


def master(cid, url, base, https_get):
    """The channel's master playlist with its variant / rendition links pointing at the relay."""
    final, text = _fetch(url, https_get)
    if "#EXTINF" in text:                      # the channel link is already a media playlist
        return media(url, https_get)
    out, expect_uri = [], False
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("#EXT-X-I-FRAME-STREAM-INF"):
            continue
        if s.startswith("#EXT-X-MEDIA") and 'URI="' in s:
            s = URI_ATTR.sub(lambda m: 'URI="%s"' % relay_link(base, cid, urllib.parse.urljoin(final, m.group(1))), s)
        elif s.startswith("#EXT-X-STREAM-INF"):
            expect_uri = True
        elif not s.startswith("#"):
            if expect_uri:
                s = relay_link(base, cid, urllib.parse.urljoin(final, s))
                expect_uri = False
            else:
                s = urllib.parse.urljoin(final, s)
        out.append(s)
    return "\n".join(out) + "\n"


def media(url, https_get, keep=KEEP_SECONDS):
    """A live media playlist cut to its newest ~keep seconds."""
    final, text = _fetch(url, https_get)
    header, segs, pending, ended = [], [], [], False
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("#"):
            if s.startswith(HEADER_TAGS):
                header.append(s)
            elif s.startswith(("#EXT-X-KEY", "#EXT-X-MAP")):
                pending.append(URI_ATTR.sub(lambda m: 'URI="%s"' % urllib.parse.urljoin(final, m.group(1)), s))
            elif s.startswith("#EXT-X-ENDLIST"):
                ended = True
            else:
                pending.append(s)
        else:
            segs.append((pending, urllib.parse.urljoin(final, s)))
            pending = []
    if ended or any(h.startswith("#EXT-X-PLAYLIST-TYPE:VOD") for h in header):
        return _join(header, segs, ["#EXT-X-ENDLIST"] if ended else [])     # not live: whole, links made absolute

    def dur(tags):
        for t in tags:
            if t.startswith("#EXTINF:"):
                try:
                    return float(t[8:].split(",")[0])
                except ValueError:
                    pass
        return 0.0

    first, total = len(segs), 0.0
    while first > 0 and (total < keep or len(segs) - first < MIN_SEGMENTS):
        first -= 1
        total += dur(segs[first][0])
    dropped = segs[:first]
    kept = segs[first:]

    # carry what the dropped segments set for the ones that follow
    key = mp = None
    disc = 0
    for tags, _ in dropped:
        for t in tags:
            if t.startswith("#EXT-X-KEY"):
                key = t
            elif t.startswith("#EXT-X-MAP"):
                mp = t
            elif t.startswith("#EXT-X-DISCONTINUITY") and not t.startswith("#EXT-X-DISCONTINUITY-SEQUENCE"):
                disc += 1
    if kept:
        tags0 = list(kept[0][0])
        if mp and not any(t.startswith("#EXT-X-MAP") for t in tags0):
            tags0.insert(0, mp)
        if key and not any(t.startswith("#EXT-X-KEY") for t in tags0):
            tags0.insert(0, key)
        # a discontinuity on the first kept segment is already counted by DISCONTINUITY-SEQUENCE on the player side
        kept[0] = (tags0, kept[0][1])

    seq_found = dseq_found = False
    new_header = []
    for h in header:
        if h.startswith("#EXT-X-MEDIA-SEQUENCE:"):
            h = "#EXT-X-MEDIA-SEQUENCE:%d" % (int(h.split(":", 1)[1]) + len(dropped))
            seq_found = True
        elif h.startswith("#EXT-X-DISCONTINUITY-SEQUENCE:"):
            h = "#EXT-X-DISCONTINUITY-SEQUENCE:%d" % (int(h.split(":", 1)[1]) + disc)
            dseq_found = True
        new_header.append(h)
    if not seq_found:
        new_header.append("#EXT-X-MEDIA-SEQUENCE:%d" % len(dropped))
    if disc and not dseq_found:
        new_header.append("#EXT-X-DISCONTINUITY-SEQUENCE:%d" % disc)
    return _join(new_header, kept, [])


def _join(header, segs, tail):
    out = list(header)
    for tags, uri in segs:
        out.extend(tags)
        out.append(uri)
    out.extend(tail)
    return "\n".join(out) + "\n"
