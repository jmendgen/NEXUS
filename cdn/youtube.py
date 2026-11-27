"""YouTube Live shortcuts for the NEXUS Live section.

NEXUS does not play or relay YouTube video. Each entry is a shortcut: when the viewer
picks one, the CDN sends Roku's External Control Protocol (ECP) a deep-link command so
the official YouTube app opens on that video (YouTube's own player, ads and terms).

* Titles/channel names come from YouTube's public oEmbed endpoint (cached for 6 hours).
* Thumbnails are relayed from i.ytimg.com through the CDN (cached in memory for 30 min).
* ECP needs "Settings > System > Advanced system settings > Control by mobile apps"
  set to Enabled (or Permissive) on the Roku.
"""
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

YOUTUBE_APP_ID = "837"          # Roku channel id of the official YouTube app
_VID = re.compile(r"^[A-Za-z0-9_-]{11}$")

DEFAULTS = [
    {"id": "yt-1", "name": "Sky News Live", "url": "https://www.youtube.com/watch?v=53SxFKpbKDE"},
    {"id": "yt-2", "name": "NBC News Live", "url": "https://www.youtube.com/watch?v=gKULTIDM-8s"},
    {"id": "yt-3", "name": "Jackson Hole Live", "url": "https://www.youtube.com/watch?v=1EiC9bvVGnk"},
    {"id": "yt-4", "name": "Cozy Fireplace", "url": "https://www.youtube.com/watch?v=mKCieTImjvU"},
]

_lock = threading.Lock()
_oembed = {}        # videoId -> (fetched, info)
_thumbs = {}        # videoId -> (fetched, bytes)


def video_id(url_or_id):
    """Accepts a watch URL, youtu.be link, /live/ or /shorts/ link, or a bare 11-character id."""
    s = (url_or_id or "").strip()
    if _VID.match(s):
        return s
    u = urllib.parse.urlparse(s)
    if u.netloc.endswith("youtu.be"):
        cand = u.path.strip("/").split("/")[0]
    else:
        cand = (urllib.parse.parse_qs(u.query).get("v") or [""])[0]
        if not cand:
            m = re.search(r"/(?:live|shorts|embed)/([A-Za-z0-9_-]{11})", u.path)
            cand = m.group(1) if m else ""
    return cand if _VID.match(cand) else ""


def oembed(vid, https_get):
    now = time.time()
    with _lock:
        hit = _oembed.get(vid)
        if hit and now - hit[0] < 6 * 3600:
            return hit[1]
    info = {}
    try:
        url = "https://www.youtube.com/oembed?format=json&url=" + urllib.parse.quote(f"https://www.youtube.com/watch?v={vid}")
        with https_get(url, timeout=6) as r:
            j = json.loads(r.read().decode("utf-8", "replace"))
        info = {"videoTitle": j.get("title", ""), "author": j.get("author_name", "")}
    except urllib.error.HTTPError as e:
        # 401 = the owner turned off embedding (it still plays in the YouTube app); 404 = removed or private
        info = {} if e.code == 401 else {"error": f"HTTP {e.code}"}
    except Exception as e:  # noqa: BLE001
        info = {"error": str(e)}
    with _lock:
        _oembed[vid] = (now, info)
    return info


def thumbnail(vid, https_get):
    """JPEG bytes for the video's thumbnail (live thumbnail first), or None."""
    now = time.time()
    with _lock:
        hit = _thumbs.get(vid)
        if hit and now - hit[0] < 1800:
            return hit[1]
    data = None
    for name in ("hqdefault_live.jpg", "hqdefault.jpg"):
        try:
            with https_get(f"https://i.ytimg.com/vi/{vid}/{name}", timeout=6, headers={"Accept": "image/*"}) as r:
                data = r.read()
            if data:
                break
        except Exception:  # noqa: BLE001
            continue
    with _lock:
        _thumbs[vid] = (now, data)
        if len(_thumbs) > 64:
            _thumbs.pop(next(iter(_thumbs)))
    return data


def public(entries, base, https_get):
    out = []
    for e in entries:
        vid = video_id(e.get("url") or e.get("videoId") or "")
        if not vid or e.get("enabled") is False:
            continue
        info = oembed(vid, https_get)
        out.append({"id": e["id"], "name": e.get("name") or info.get("videoTitle") or vid, "videoId": vid,
                    "author": info.get("author", ""), "videoTitle": info.get("videoTitle", ""),
                    "available": "error" not in info,
                    "thumb": f"{base}/yt/thumb/{vid}.jpg", "watchUrl": f"https://www.youtube.com/watch?v={vid}"})
    return out


def _ecp(ip, path, method="GET", timeout=4):
    req = urllib.request.Request(f"http://{ip}:8060{path}", data=b"" if method == "POST" else None, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read().decode("utf-8", "replace")


def launch(ip, vid):
    """Ask the Roku at `ip` to open the YouTube app on `vid`. Returns {ok, error?}."""
    try:
        _, apps = _ecp(ip, "/query/apps")
        if f'id="{YOUTUBE_APP_ID}"' not in apps:
            return {"ok": False, "error": "YouTube app isn't installed on this Roku"}
    except urllib.error.HTTPError as e:
        if e.code == 403:
            return {"ok": False, "error": "Turn on Settings > System > Advanced > Control by mobile apps"}
        return {"ok": False, "error": f"Roku ECP error {e.code}"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"Can't reach this Roku's control port ({ip}:8060)"}
    try:
        code, _ = _ecp(ip, f"/launch/{YOUTUBE_APP_ID}?contentId={vid}&mediaType=live", "POST")
        return {"ok": 200 <= code < 300}
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": f"Roku refused the launch (HTTP {e.code})"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)}
