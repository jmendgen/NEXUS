#!/usr/bin/env python3
"""Build the "Racing Years" screensaver photo sets from openly licensed photos on Wikimedia Commons.

For every year 1970-1989 it walks Commons' "<year> in Formula One" category tree (period photos of that
season's races, drivers and teams; the "season cars" branch is skipped because it is mostly modern museum
and demo shots), keeps landscape JPEGs under a free licence (public domain, CC0, CC BY, CC BY-SA), picks
PER_YEAR of them at random (spread across races), and saves each one pre-fitted to 1280x720 so the Roku
never has to scale it:

    cdn/media/images/screensaver/<decade>/<year>-NN.jpg      (git-ignored; re-run this script to rebuild)
    cdn/data/screensaver.json                                (captions, credits, licences, source pages)

Captions are the ones given on each file's Commons page (English when the page has one). Credits name the
photographer and licence, as CC BY / BY-SA require; the screensaver shows them under each caption.

    python3 tools/fetch_screensaver.py              # list + download (resumes; cached API answers)
    python3 tools/fetch_screensaver.py --list-only  # pick photos, write the manifest, no downloads
"""
import html
import io
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "cdn"))
from tls import CONTEXT  # noqa: E402  (certificates are always verified)

API = "https://commons.wikimedia.org/w/api.php"
OUT_IMG = os.path.join(ROOT, "cdn", "media", "images", "screensaver")
MANIFEST = os.path.join(ROOT, "cdn", "data", "screensaver.json")
CACHE = os.path.join(ROOT, "tools", "build", "screensaver_cache.json")
# short English captions written from each file's Commons description (many are Dutch, German, French or
# Italian archive records); a file not listed here falls back to its Commons description
CAPTIONS = os.path.join(ROOT, "tools", "screensaver_captions.json")
YEARS = range(1970, 1990)
PER_YEAR = 12                      # 12 a year = 120 per decade
W, H = 1280, 720
GAP = 1.0                          # seconds between Wikimedia requests
SKIP_CATS = ("season cars", "replica", "museum", "festival of speed", "historic")
SKIP_WORDS = ("museum", "replica", "goodwood", "festival", "historic", "classic", "revival", "exhibit",
              "display", "collection", "auction", "model car", "scale model", "toy",
              # lap charts, and nothing grim on a screensaver (fatal or serious crashes)
              "rundentabelle", "round table", "fatal", "accident", "crash", "verongelukt", "unfall", "wreck",
              "funeral", "begrafenis", "miss grand prix", "ongeluk", "gewonden", "balustrade",
              # later events with old cars, and things that aren't racing photos
              "mille miglia", "oldtimer", "oude-auto", "concours", "papercraft", "solar", "now owned", "ex nigel", "juventus")
# near-duplicates of a picked photo, and files whose year or subject is unclear
EXCLUDE = {
    "File:Grote drukte tijdens het Grand Prix-feest op zaterdagavond. NL-HlmNHA 54016524 01.JPG",
    "File:Bandentesten voor Grand Prix Zandvoort Huub Rothengatter in wagen, Bestanddeelnr 933-0413.jpg",
    "File:Johnny Parsons' 91 Car (55198443048).jpg",
    "File:John Surtees (l) en Jackie Stewart, Bestanddeelnr 924-6611.jpg",
    "File:Aangekocht van United Photos de Boer bv. - Negatiefnummer 25453 K 17 A. - Gepubliceerd in het Haarlems Dagblad dd.26-08-85. Identificatienummer 54-01693501, NL-HlmNHA 54016935 01.JPG",
    "File:Motoparkraceway.jpg",
    "File:IMSMasterControlTower1988.JPG",
    "File:Senna Imola89 Incar.jpeg",
    "File:Giuseppe Attene - Fiat 127 gr.A.jpg",
    "File:1987 Indianapolis 500 (50042562613).jpg",
    "File:Veel publiek tijdens het Zandvoort Concours. NL-HlmNHA 54005221.JPG",
    "File:Pancho Carter's - 29 Car (55198444798).jpg",
    "File:Zandvoort circuit Medespeler van de bekende tv-serie Het A-team.JPG",
    "File:Ochtendloop op het circuit. NL-HlmNHA 54005249.JPG",
    "File:Harry Vermeegen presenteert Knok-out show in Zandvoort, overzicht, Bestanddeelnr 933-0054.jpg",
}
FREE = re.compile(r"^(cc0|public domain|pd|cc[ -]by(-sa)?( \d\.\d)?( [a-z]{2,})?)$", re.I)


def user_agent():
    contact = ""
    try:
        with open(os.path.join(ROOT, "cdn", "data", "db.json")) as f:
            contact = json.load(f).get("settings", {}).get("wikimediaContact", "")
    except (OSError, ValueError):
        pass
    who = f"personal Roku media server; {contact}" if contact else "personal Roku media server"
    return f"NEXUS-VOD-demo/1.0 ({who}) python-urllib"


UA = user_agent()
try:
    with open(CAPTIONS, encoding="utf-8") as _f:
        HAND = json.load(_f)
except (OSError, ValueError):
    HAND = {}
_last = [0.0]


def get(url, tries=6):
    for attempt in range(tries):
        wait = GAP - (time.time() - _last[0])
        if wait > 0:
            time.sleep(wait)
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=40, context=CONTEXT) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt < tries - 1:
                try:
                    pause = int(e.headers.get("Retry-After") or 0)
                except ValueError:
                    pause = 0
                pause = max(pause, 30 * (attempt + 1))
                print(f"   Wikimedia {e.code}; waiting {pause}s", flush=True)
                time.sleep(pause)
                continue
            raise
        finally:
            _last[0] = time.time()


def api(**p):
    p.update(format="json", formatversion="2")
    return json.loads(get(API + "?" + urllib.parse.urlencode(p)))


def load_cache():
    try:
        with open(CACHE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_cache(c):
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    with open(CACHE, "w") as f:
        json.dump(c, f)


def subcats(cat):
    out, cont = [], {}
    while True:
        d = api(action="query", list="categorymembers", cmtitle=cat, cmtype="subcat", cmlimit=500, **cont)
        out += [m["title"] for m in d["query"]["categorymembers"]]
        if "continue" not in d:
            return out
        cont = d["continue"]


def files_in(cat):
    """Files directly in a category, with a 1280px thumbnail URL and the licence/caption metadata."""
    out, cont = [], {}
    while True:
        d = api(action="query", generator="categorymembers", gcmtitle=cat, gcmtype="file", gcmlimit=100,
                prop="imageinfo", iiprop="url|size|mime|extmetadata", iiurlwidth=W, uselang="en",
                iiextmetadatafilter="ImageDescription|Artist|Credit|LicenseShortName|LicenseUrl|DateTimeOriginal|ObjectName",
                **cont)
        for p in d.get("query", {}).get("pages", []):
            ii = (p.get("imageinfo") or [{}])[0]
            md = {k: (v or {}).get("value", "") for k, v in (ii.get("extmetadata") or {}).items()}
            out.append({"title": p["title"], "w": ii.get("width", 0), "h": ii.get("height", 0),
                        "mime": ii.get("mime", ""), "thumb": ii.get("thumburl", ""),
                        "page": ii.get("descriptionurl", ""), "md": md})
        if "continue" not in d:
            return out
        cont = d["continue"]


def crawl(year, cache, wide=False):
    """wide: the year's whole "in motor racing" tree (sports cars, Le Mans, touring cars, rallies), for
    seasons with too few Formula One photos."""
    key = f"{year}+" if wide else str(year)
    if key in cache:
        return cache[key]
    print(f"{year}: reading Commons categories{' (all motor racing)' if wide else ''}", flush=True)
    root = f"Category:{year} in motor racing" if wide else f"Category:{year} in Formula One"
    seen, queue, found = set(), [(root, 0)], {}
    while queue:
        cat, depth = queue.pop(0)
        if cat in seen or any(s in cat.lower() for s in SKIP_CATS):
            continue
        seen.add(cat)
        for f in files_in(cat):
            f["cat"] = cat
            found.setdefault(f["title"], f)
        if depth < (4 if wide else 3):
            queue += [(c, depth + 1) for c in subcats(cat)]
    cache[key] = list(found.values())
    save_cache(cache)
    return cache[key]


def plain(s):
    s = re.sub(r"<br\s*/?>", " ", s or "", flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()


def usable(f, year):
    if f["title"] in EXCLUDE:
        return False
    md = f["md"]
    if "schlegelmilch" in plain(md.get("Artist", "")).lower():
        return False                            # his studio reserves all rights, whatever a file page says
    lic = plain(md.get("LicenseShortName", ""))
    if not FREE.match(lic):
        return False
    if f["mime"] != "image/jpeg" or f["w"] < 1000 or f["h"] < 560 or f["w"] / max(1, f["h"]) < 1.25:
        return False
    text = (f["title"] + " " + plain(md.get("ImageDescription", "")) + " " + f["cat"]).lower()
    if any(w in text for w in SKIP_WORDS):
        return False
    if len(plain(md.get("ImageDescription", ""))) < 8:   # no caption to show
        return False
    if re.search(r"(?<!\d)(199\d|20[0-2]\d)(?!\d)", plain(md.get("ImageDescription", ""))):
        return False                            # described as taken later (shows, museums, restorations)
    other = [int(y) for y in re.findall(r"(?<!\d)(19[5-9]\d|20\d\d)(?!\d)", f["title"])]
    if other and year not in other:            # file named after another year
        return False
    taken = plain(md.get("DateTimeOriginal", ""))
    m = re.search(r"(19\d\d|20\d\d)", taken)
    if m and int(m.group(1)) != year:          # dated, but not from this season (later photos of old cars)
        return False
    return True


def caption_of(f):
    if f["title"] in HAND:
        return HAND[f["title"]]
    d = plain(f["md"].get("ImageDescription", ""))
    if not d or len(d) < 6:
        d = re.sub(r"\.(jpe?g)$", "", f["title"][5:], flags=re.I)
        d = re.sub(r",?\s*Bestanddeelnr\s*[\d-]+", "", d)
    d = re.sub(r"^(English|Nederlands|Deutsch|Italiano|Français):\s*", "", d)
    if len(d) > 140:
        d = d[:137].rsplit(" ", 1)[0] + "…"
    return d


def credit_of(f):
    md = f["md"]
    who = plain(md.get("Artist", "")) or plain(md.get("Credit", "")) or "Unknown photographer"
    who = re.sub(r"\s*\(.*?talk.*?\)", "", who)
    who = re.sub(r"\s*/\s*neg\. stroken.*$", "", who)                  # Nationaal Archief series note
    who = re.sub(r"^https?://(www\.)?flickr\.com/photos/([^/]+)/?$", r"\2", who)
    who = re.sub(r"^(Unknown author)+$", "Unknown photographer", who)
    who = re.sub(r"^Spurzem - ", "", who)
    who = re.sub(r"( for Anefo)+", " for Anefo", who)
    who = re.sub(r"\s+-\s+he has provided.*$", "", who)
    if len(who) > 60:
        who = who[:57].rsplit(" ", 1)[0] + "…"
    return f"Photo: {who} · {plain(md.get('LicenseShortName', ''))} · Wikimedia Commons"


def pick(year, files):
    rng = random.Random(year)              # same picks on every run
    by_cat, seen = {}, set()
    for f in files:
        base = re.sub(r"\s*\((cropped|\d+)\)|\s+\d+\b|\.\w+$", "", f["title"].lower())
        if base in seen:                    # "(cropped)" / numbered copies of the same photo
            continue
        seen.add(base)
        by_cat.setdefault(f["cat"], []).append(f)
    for v in by_cat.values():
        rng.shuffle(v)
    cats = list(by_cat)
    rng.shuffle(cats)
    out = []
    while len(out) < PER_YEAR and any(by_cat.values()):
        for c in cats:                      # round-robin across races so one podium doesn't fill the year
            if by_cat[c] and len(out) < PER_YEAR:
                out.append(by_cat[c].pop())
    return out


def fit(data):
    """1280x720: near-16:9 photos are filled (slight top bias keeps heads); others sit on a blurred copy."""
    from PIL import Image, ImageFilter, ImageOps  # noqa: PLC0415
    im = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    r = im.width / im.height
    if r >= 1.55:
        return ImageOps.fit(im, (W, H), Image.LANCZOS, centering=(0.5, 0.42))
    bg = ImageOps.fit(im, (W, H), Image.LANCZOS).filter(ImageFilter.GaussianBlur(28))
    bg = Image.blend(bg, Image.new("RGB", (W, H), (0, 0, 0)), 0.45)
    fg = im.copy()
    fg.thumbnail((W, H), Image.LANCZOS)
    bg.paste(fg, ((W - fg.width) // 2, (H - fg.height) // 2))
    return bg


def main():
    list_only = "--list-only" in sys.argv
    cache = load_cache()
    manifest = {"title": "Racing Years", "source": "Wikimedia Commons", "perYear": PER_YEAR, "sets": {}}
    picks, spare = {}, {}
    for year in YEARS:
        files = {f["title"]: f for f in crawl(year, cache) if usable(f, year)}
        if len(files) < PER_YEAR:
            for f in crawl(year, cache, wide=True):
                if f["title"] not in files and usable(f, year):
                    files[f["title"]] = f
        files = list(files.values())
        chosen = pick(year, files)
        picks[year] = chosen
        spare[year] = [f for f in files if f not in chosen]
        random.Random(year + 1).shuffle(spare[year])
        print(f"{year}: {len(files)} usable, picked {len(chosen)}", flush=True)
    # a decade short of PER_YEAR x 10 (a few thin seasons) is topped up from its other years
    for d0 in range(YEARS.start, YEARS.stop, 10):
        yrs = [y for y in YEARS if d0 <= y < d0 + 10]
        need = PER_YEAR * 10 - sum(len(picks[y]) for y in yrs)
        while need > 0 and any(spare[y] for y in yrs):
            for y in sorted(yrs, key=lambda y: len(picks[y])):
                if need > 0 and spare[y]:
                    picks[y].append(spare[y].pop())
                    need -= 1
    for year in YEARS:
        chosen = picks[year]
        decade = f"{year // 10 * 10}s"
        for i, f in enumerate(chosen, 1):
            name = f"{year}-{i:02d}.jpg"
            path = os.path.join(OUT_IMG, decade, name)
            if not list_only and not os.path.exists(path):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                fit(get(f["thumb"])).save(path, "JPEG", quality=82, optimize=True, progressive=False)
            manifest["sets"].setdefault(decade, []).append({
                "img": f"/media/images/screensaver/{decade}/{name}", "year": year,
                "caption": caption_of(f), "credit": credit_of(f),
                "license": plain(f["md"].get("LicenseShortName", "")), "licenseUrl": f["md"].get("LicenseUrl", ""),
                "file": f["title"], "page": f["page"]})
    with open(MANIFEST, "w") as fh:
        json.dump(manifest, fh, indent=1, ensure_ascii=False)
    print({k: len(v) for k, v in manifest["sets"].items()})


if __name__ == "__main__":
    main()
