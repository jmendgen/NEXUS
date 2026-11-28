"""Hand-off to other streaming channels on the Roku (Discover > Director / Actor > "Where to watch").

A title that isn't in the NEXUS catalogue can still be watched in another channel. The Roku app
can't start another channel itself, so it asks the CDN, which sends Roku External Control
Protocol (ECP) commands to the Roku's own LAN address, port 8060 (the same route as the YouTube
hand-off in youtube.py):

1. GET  /query/apps                       is that channel installed?
2. POST /launch/<channel>?contentId=<id>&mediaType=movie|series
                                          the channel's own deep link: it opens on the title
   POST /search/browse?...&provider-id=<channel>&launch=true
                                          only when there is no usable id (iTunes store ids)
3. POST /install/<channel>                channel missing: open its Channel Store page

Roku must allow it: Settings > System > Advanced system settings > Control by mobile apps >
Network access "Default" or "Permissive". The BrightScript simulator has no other channels, so
there the app shows the web link instead.
"""
import re
import urllib.error
import urllib.parse
import urllib.request

# service key -> (Roku channel id, Wikidata's id is the channel's own deep-link contentId).
# Netflix: title id; Prime Video: ASIN; Disney+: content id; Max: urn:hbo:...; Hulu: UUID;
# Apple TV: umc.cmc.* id; Paramount+: content id; Peacock: asset id; Tubi: numeric id.
# An iTunes store id isn't an Apple TV content id, so iTunes falls back to Roku Search in Apple TV.
CHANNELS = {
    "netflix": ("12", True),
    "prime": ("13", True),
    "disney": ("291097", True),
    "max": ("61322", True),
    "hulu": ("2285", True),
    "appletv": ("551012", True),
    "itunes": ("551012", False),
    "paramount": ("31440", True),
    "peacock": ("593099", True),
    "tubi": ("41468", True),
}


def deep_link_id(service, content_id):
    """The contentId a channel's deep link expects, from the id Wikidata stores."""
    cid = (content_id or "").strip()
    if service == "max":                       # Wikidata: "feature/urn:hbo:feature:..." -> "urn:hbo:feature:..."
        cid = cid.split("/", 1)[1] if cid.startswith(("feature/", "series/", "movie/")) else cid
    return cid


NAMES = {"12": "Netflix", "13": "Prime Video", "291097": "Disney+", "61322": "Max", "2285": "Hulu",
         "551012": "Apple TV", "31440": "Paramount+", "593099": "Peacock", "41468": "Tubi"}


def _ecp(ip, path, method="GET", timeout=4):
    req = urllib.request.Request(f"http://{ip}:8060{path}", data=b"" if method == "POST" else None, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.status, r.read().decode("utf-8", "replace")


def _media_type(kind):
    k = (kind or "").lower()
    return "series" if ("series" in k or "miniseries" in k) else "movie"


def _search_query(title, year, kind, channel=None, launch=False):
    q = {"keyword": title, "title": title, "type": "tv-show" if _media_type(kind) == "series" else "movie"}
    if channel:
        q.update({"provider-id": channel, "launch": "true" if launch else "false"})
    if year:
        q["match-any"] = "true"
    return "/search/browse?" + urllib.parse.urlencode(q)


def installed(ip):
    """{channel id: name} of the channels on this Roku, or raises with a user-facing message."""
    try:
        _, xml = _ecp(ip, "/query/apps")
    except urllib.error.HTTPError as e:
        if e.code == 403:
            raise RuntimeError("Allow it on the Roku: Settings > System > Advanced system settings > "
                               "Control by mobile apps > Network access: Default") from e
        raise RuntimeError(f"Roku control error {e.code}") from e
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(f"Can't reach this Roku's control port ({ip}:8060)") from e
    return {m.group(1): m.group(2) for m in re.finditer(r'<app id="([^"]+)"[^>]*>([^<]*)</app>', xml)}


def _launch(ip, path, chan):
    """POST a launch. Slow channels (Disney+) only answer once they are up, so wait longer, and on a
    timeout ask the Roku which channel is in front before calling it a failure."""
    try:
        _ecp(ip, path, "POST", timeout=9)
    except urllib.error.HTTPError:
        raise
    except Exception:  # noqa: BLE001
        try:
            _, xml = _ecp(ip, "/query/active-app", timeout=4)
        except Exception:  # noqa: BLE001
            xml = ""
        if f'id="{chan}"' not in xml:
            raise


def simulator(ip):
    """True for the BrightScript simulator (brs-desktop answers ECP but can't run other channels)."""
    try:
        _, xml = _ecp(ip, "/query/device-info", timeout=3)
    except Exception:  # noqa: BLE001
        return False
    return "BrightScript Simulator" in xml or "<serial-number>1G0BRS" in xml


def handoff(ip, action, service="", content_id="", title="", year=0, kind="Film"):
    """action: 'open' (channel), 'install' (Channel Store page) or 'search' (Roku Search).
    -> {ok, method, message, ...}"""
    try:
        apps = installed(ip)
    except RuntimeError as e:
        return {"ok": False, "error": str(e), "unreachable": True}
    if simulator(ip) or not [a for a in apps if a not in ("dev", "home")]:
        return {"ok": False, "simulator": True,
                "error": "The simulator can't open other channels (a Roku can)"}
    try:
        if action == "search":
            _ecp(ip, _search_query(title, year, kind), "POST")
            return {"ok": True, "method": "search", "message": "Showing Roku Search"}
        chan, direct = CHANNELS.get(service, (None, False))
        if not chan:
            _ecp(ip, _search_query(title, year, kind), "POST")
            return {"ok": True, "method": "search", "message": "No Roku channel for this service: showing Roku Search"}
        name = apps.get(chan) or NAMES.get(chan, service)
        mt = _media_type(kind)
        if action == "install" or chan not in apps:
            if action != "install":
                return {"ok": False, "notInstalled": True, "channel": chan, "channelName": NAMES.get(chan, service),
                        "error": f"{NAMES.get(chan, service)} isn't installed on this Roku"}
            qs = urllib.parse.urlencode({"contentId": content_id, "mediaType": mt}) if direct and content_id else ""
            _ecp(ip, f"/install/{chan}" + ("?" + qs if qs else ""), "POST")
            return {"ok": True, "method": "install", "message": f"Opening {NAMES.get(chan, service)} in the Channel Store"}
        content_id = deep_link_id(service, content_id)
        if direct and content_id:
            qs = urllib.parse.urlencode({"contentId": content_id, "mediaType": mt})
            path = f"/launch/{chan}?{qs}"
            _launch(ip, path, chan)
            return {"ok": True, "method": "deeplink", "channelName": name, "message": f"Opening in {name}", "ecp": path}
        path = _search_query(title, year, kind, chan, launch=True)
        _ecp(ip, path, "POST")
        return {"ok": True, "method": "search-launch", "channelName": name, "message": f"Finding it in {name}", "ecp": path}
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": f"The Roku refused the hand-off (HTTP {e.code})"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"Hand-off failed: {e}"}
