"""NEXUS Retro TV — FAST (free ad-supported streaming TV) channel engine.

* Content: public-domain / Creative-Commons video from the Internet Archive only
  (search is filtered on each item's licenseurl).
* Each channel has a theme query. The CDN resolves a pool of playable MP4 programmes
  (cached on disk for a week) and builds a deterministic 24-hour line-up per local day.
* /api/fast/...  endpoints in server.py expose channels, an EPG window and "tune"
  (current programme + offset so the viewer joins in progress, like broadcast TV).
"""
import html
import json
import os
import random
import re
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

# public domain or Creative Commons, but never NonCommercial (these channels carry ads)
LICENSE_FILTER = "(licenseurl:*publicdomain* OR licenseurl:*creativecommons*) AND NOT licenseurl:*-nc*"
# Nexus TV (no ads): any Creative Commons licence, non-commercial ones included
LICENSE_CC_ANY = "(licenseurl:*publicdomain* OR licenseurl:*creativecommons*)"
UA = "NexusCDN/1.0 (personal media server; Internet Archive public-domain FAST channels)"
POOL_TTL = 7 * 86400
FEED_TTL = 3600              # podcast-feed stations re-read their feed every hour
ITUNES = "{http://www.itunes.com/dtds/podcast-1.0.dtd}"
PREFERRED_FORMATS = ["h.264", "h.264 IA", "512Kb MPEG4", "MPEG4"]

DEFAULT_CHANNELS = [
    {"id": "western", "number": 1, "name": "Western Trail", "color": "0xB4553CFF",
     "collections": ["classic_tv"], "query": "western OR cowboy OR \"lone ranger\" OR bonanza OR \"cisco kid\" OR \"roy rogers\"",
     "minLength": 600, "maxLength": 5400},
    {"id": "comedy", "number": 2, "name": "Comedy Classics", "color": "0xC8A45CFF",
     "collections": ["classic_tv"], "query": "comedy OR sitcom OR lucy OR \"jack benny\" OR \"beverly hillbillies\" OR \"burns and allen\"",
     "minLength": 600, "maxLength": 3600},
    {"id": "mystery", "number": 3, "name": "Mystery & Detective", "color": "0x46637FFF",
     "collections": ["classic_tv"], "query": "detective OR mystery OR sherlock OR dragnet OR crime OR \"boston blackie\"",
     "minLength": 600, "maxLength": 3600},
    {"id": "gameshow", "number": 4, "name": "Game & Variety", "color": "0x7A7A52FF",
     "collections": ["classic_tv"], "query": "\"you bet your life\" OR \"game show\" OR quiz OR variety OR \"cavalcade of stars\"",
     "minLength": 600, "maxLength": 3600},
    {"id": "cartoons", "number": 5, "name": "Cartoon Matinee", "color": "0xD9822BFF",
     "collections": ["classic_cartoons", "animationandcartoons"], "query": "cartoon OR animation OR popeye OR fleischer OR \"looney\"",
     "minLength": 240, "maxLength": 2400},
    {"id": "scifi", "number": 6, "name": "Sci-Fi Serials", "color": "0x5E8C8AFF",
     "collections": ["classic_tv", "feature_films", "serials"], "query": "\"science fiction\" OR \"flash gordon\" OR \"space patrol\" OR \"captain video\" OR rocket OR \"outer space\"",
     "minLength": 600, "maxLength": 6000},
    {"id": "noir", "number": 7, "name": "Film Noir", "color": "0x3A3A3AFF",
     "collections": ["feature_films", "film_noir"], "query": "\"film noir\" OR noir",
     "minLength": 3000, "maxLength": 7800},
    {"id": "creature", "number": 8, "name": "Creature Features", "color": "0x6E3B5EFF",
     "collections": ["feature_films", "SciFi_Horror"], "query": "horror OR monster OR creature OR zombie OR vampire",
     "minLength": 3000, "maxLength": 7800},
    {"id": "commercials", "number": 9, "name": "Retro Commercials", "color": "0xA8543AFF",
     "collections": ["classic_tv_commercials"], "query": "commercial OR commercials OR ads",
     "minLength": 20, "maxLength": 3600, "items": 40, "perShow": 25},
    {"id": "educational", "number": 10, "name": "Educational Films", "color": "0x8A7F5AFF",
     "collections": ["prelinger"], "query": "educational OR \"social guidance\" OR science OR safety OR industrial",
     "minLength": 420, "maxLength": 3000},
]


WORLDTV_PART = 1800        # "recordings" channels: one long TV News Archive file split into 30-minute blocks


# Nexus TV: ten channels of computer & tech television from the Internet Archive collection
# "Computers & Technology Videos" (archive.org/details/computersandtechvideos), 1980s to 2010s.
# Streamed from archive.org without ads. "licence": "cc" accepts any Creative Commons licence
# (most of these shows are BY-NC-SA, fine without ads); "collection" trusts a collection the
# Internet Archive runs with the show's producer (Computer Chronicles, Net Cafe).
NEXUS_CHANNELS = [
    {"id": "chron80", "series": "Computer Chronicles", "number": 1, "name": "Chronicles '80s", "region": "1983–1989 · Computer Chronicles",
     "color": "0xD7263DFF", "collections": ["computerchronicles"], "licence": "collection",
     "years": [1983, 1989], "excludePrefix": "ar_", "minLength": 900, "maxLength": 2400, "items": 70, "perShow": 1},
    {"id": "chron90", "series": "Computer Chronicles", "number": 2, "name": "Chronicles '90s", "region": "1990–2002 · Computer Chronicles",
     "color": "0xC8A45CFF", "collections": ["computerchronicles"], "licence": "collection",
     "years": [1990, 2002], "excludePrefix": "ar_", "minLength": 900, "maxLength": 2400, "items": 70, "perShow": 1},
    {"id": "netcafe", "series": "Net Cafe", "number": 3, "name": "Net Cafe", "region": "1996–2002 · the early web",
     "color": "0x46637FFF", "collections": ["netcafe"], "licence": "collection",
     "minLength": 900, "maxLength": 2400, "items": 70, "perShow": 1},
    {"id": "bbs", "series": "Retro computing", "number": 4, "name": "Bulletin Board", "region": "1980s computing · BBS & Apple II",
     "color": "0x7A7A52FF", "collections": ["bbs_documentary", "kansasfest"], "licence": "cc",
     "minLength": 600, "maxLength": 5400, "items": 50, "perShow": 2},
    {"id": "dltv", "series": "DL.TV", "number": 5, "name": "DL.TV", "region": "2005–2009 · digital life",
     "color": "0x5E8C8AFF", "collections": ["dl-tv"], "licence": "cc",
     "minLength": 600, "maxLength": 5400, "items": 60, "perShow": 1},
    {"id": "cranky", "series": "Cranky Geeks", "number": 6, "name": "Cranky Geeks", "region": "2006–2010 · tech panel",
     "color": "0xD9822BFF", "collections": ["crankygeeks"], "licence": "cc",
     "minLength": 600, "maxLength": 5400, "items": 60, "perShow": 1},
    {"id": "digg", "series": "Diggnation", "number": 7, "name": "Diggnation", "region": "2005–2012 · web culture",
     "color": "0x2D5DA8FF", "collections": ["diggnationseries"], "licence": "cc",
     "minLength": 600, "maxLength": 5400, "items": 60, "perShow": 1},
    {"id": "hak5", "series": "Hak5", "number": 8, "name": "Hak5", "region": "2005–2013 · hacking & DIY",
     "color": "0x3E7C59FF", "collections": ["hak5show"], "licence": "cc",
     "minLength": 600, "maxLength": 5400, "items": 60, "perShow": 1},
    {"id": "benheck", "series": "The Ben Heck Show", "number": 9, "name": "Ben Heck Show", "region": "2010–2014 · hardware hacks",
     "color": "0xB4553CFF", "collections": ["benheckshow"], "licence": "cc",
     "minLength": 300, "maxLength": 3600, "items": 70, "perShow": 1},
    {"id": "tnt", "series": "Tech News Today", "number": 10, "name": "Tech News Today", "region": "2010–2016 · daily tech news",
     "color": "0x8A1538FF", "collections": ["tech-news-today"], "licence": "cc",
     "minLength": 900, "maxLength": 5400, "items": 60, "perShow": 1},
]



# Nexus TV, four more sections (each its own guide tab), 15 channels each, numbered from 1 within the section:
#   nasa     NASA+ (02-09, NASA's own streaming service, see NASAPLUS_RULES) and NASA's film archive on the Internet
#            Archive (10-15; US government work, mostly untagged, so the collection is trusted).
#            Channel 1, NASA Live, is NASA's own live stream and lives in db.json nexustvLive (see ardlive.py).
#   history  European history: documentaries from trusted collections plus silent films to 1929
#   architecture  Bauhaus-era avant-garde (picked silent uploads) and mid-century architecture and design films
#   aviation aviation films from the same trusted sources (uploader-tagged public domain only up to 1963)
def _sec(section, series, number, cid, name, region, color, collections, query, licence=None, years=None, **kw):
    if isinstance(collections, tuple):            # (collections, licence) shared by a whole section
        collections, licence = collections
    c = {"id": cid, "section": section, "series": series, "number": number, "name": name, "region": region,
         "color": color, "collections": collections, "query": query,
         "minLength": 60, "maxLength": 3600, "items": 60, "perShow": 1, "ads": False}
    if licence:
        c["licence"] = licence
    if years:
        c["years"] = years
    c.update(kw)
    return c


_NASA = (["nasa"], "collection")
_NASA_ANY = ([], "collection")                     # the query below limits it to NASA or public domain items
_PD_OR_NASA = ("(collection:nasa OR creator:(NASA) OR collection:FedFlix OR collection:prelinger) "
               "AND NOT title:(hoax OR fake OR conspiracy OR horoscope OR zodiac) AND ")
_H_DOCS = "(collection:prelinger OR collection:FedFlix OR collection:usgovfilms OR collection:universal_newsreels OR collection:wwIIarchive)"
_H_SILENT = "((collection:silent_films OR collection:feature_films) AND year:[1895 TO 1929])"
_H_NOT = (" AND NOT title:(trailer OR game OR stag OR fetish OR sex OR subtitles OR popeye OR dub OR podcast OR remix OR riedizione "
          "OR remastered OR restored OR restoration OR bluray OR \"new score\" OR quixote OR olympia "
          "OR hearing OR committee OR subcommittee OR nomination OR nominations OR relations OR byrd)")
_HIST = ([], "collection")
_ARC = ([], "collection")                          # the query itself limits it to trusted sources or picked uploads
_ARC_NOT = ' AND NOT title:(trailer OR "home movie" OR "home movies" OR amateur OR moroder OR remastered OR restored OR colourised OR colorized)'
# silent uploads only (checked for an audio track); the scored uploads of the same films are left out
_ARC_AVANT = ["1930-laszlo-moholy-nagy-ein-lichstpiel-schwarz-weisss-grau-4-k", "silent-rhythmus-21", "silent-rhythmus-23",
              "silent-symphonie-diagonale-aka-symphonie-diaganale", "LichtspielOpusI", "LichtspielOpusII", "LichtspielOpusIII",
              "LichtspielOpusIV"]
_ARC_CITYSYM = ["berlin-symphony-of-a-great-city_1928", "man-with-a-movie-camera_1929", "silent-manhatta"]                         # the query itself limits it to the trusted sources


def _h(docs, silent):
    """European history: documentaries from the trusted collections, plus silent films (to 1929) on historical subjects."""
    return f"(({_H_DOCS} AND title:({docs})) OR ({_H_SILENT} AND title:({silent}))){_H_NOT}"
_AV_TRUST = ("(collection:prelinger OR collection:FedFlix OR collection:usgovfilms OR collection:nasa OR collection:universal_newsreels "
             "OR collection:wwIIarchive OR (licenseurl:*publicdomain* AND year:[1900 TO 1963]))")
_AV_Q = _AV_TRUST + " AND NOT title:(trailer OR game OR simulator OR alien OR aliens OR ufo OR ufos) AND "
_AV = ([], "collection")                           # the query itself limits it to the trusted sources
_AV_NEWS = (["universal_newsreels"], None)

# ---- NASA+ (plus.nasa.gov): NASA's own streaming service. Its catalogue is public (WordPress REST) and every
# video is a plain HLS stream on nasaplus.akamaized.net. NASA media guidelines allow non-commercial, informational
# use with NASA credited and no implied endorsement; no NASA insignia is shown. Kids and Spanish videos are left
# out at the user's request, and so are partner productions (Sesame Workshop's Elmo, PBS's SciGirls) and trailers.
NASAPLUS_API = "https://plus.nasa.gov/wp-json/wp/v2/"
NASAPLUS_TTL = 6 * 3600
NASAPLUS_SKIP_TOPICS = {"Kids", "Español"}
NASAPLUS_SKIP_SERIES = {"Elmo Visits NASA", "Sci-Girls", "NASA STEM Stars en Español"}
NASAPLUS_SKIP = r"elmo|scigirls|sci-girls|español|hispan@s|trailer|teaser"
_NP_HIST = r"apollo|mercury|gemini|jpl and the space age|armstrong|skylab|shuttle|\bsts-|birth of nasa"
# Each video goes to the first channel whose rule matches (t = title, tp = topics, s = title + series + keywords).
NASAPLUS_RULES = [
    ("history", lambda t, tp, s: re.search(_NP_HIST, s) or re.search(r"\b19[5-9]\d\b", t)),
    ("moon", lambda t, tp, s: re.search(r"artemis|moon|lunar|orion|\bsls\b", s)),
    ("universe", lambda t, tp, s: "The Universe" in tp or re.search(r"webb|hubble|chandra|black hole|galax|telescope|roman space|universe|nebula|star", s)),
    ("planets", lambda t, tp, s: "Solar System" in tp or re.search(r"mars|europa|jupiter|saturn|asteroid|osiris|lucy|psyche|titan|venus|planet|\bsun\b|solar|comet|pluto|new horizons", s)),
    ("earth", lambda t, tp, s: "Earth" in tp or re.search(r"earth|climate|landsat|ocean|cryosphere|fires|\bice\b|hurricane", s)),
    ("flight", lambda t, tp, s: tp & {"Aeronautics", "Technology"} or re.search(r"x-59|quesst|aircraft|aeronaut|flight|robot|technology", s)),
    ("humans", lambda t, tp, s: "Humans In Space" in tp or re.search(r"station|astronaut|\biss\b|spacewalk|crew", s)),
    ("history", lambda t, tp, s: "History" in tp),
    ("people", lambda t, tp, s: True),
]
_NP = ([], None)


def nasaplus_sort(videos, topics, series):
    """NASA+ catalogue -> {rule key: [programme, ...]}; each video lands on one channel only."""
    out = {}
    for x in videos:
        m = x.get("meta") or {}
        url = m.get("video-url") or ""
        rt = int(float(m.get("runtime") or 0))
        if not url.startswith("https://nasaplus.akamaized.net/") or not url.endswith(".m3u8") or rt < 90:
            continue
        t = html.unescape(x["title"]["rendered"]).strip()
        tp = {topics.get(i, "") for i in x.get("topic") or []}
        sr = {series.get(i, "") for i in x.get("series") or []}
        s = (t + " " + " ".join(sr) + " " + (m.get("keywords") or "")).lower()
        if tp & NASAPLUS_SKIP_TOPICS or sr & NASAPLUS_SKIP_SERIES or m.get("language") == "Spanish" or re.search(NASAPLUS_SKIP, s):
            continue
        key = next(k for k, rule in NASAPLUS_RULES if rule(t, tp, s))
        show = next(iter(sorted(n for n in sr if n)), "") or "NASA+"
        out.setdefault(key, []).append({
            "title": t[:90], "show": show[:60], "date": (x.get("date") or "")[:10], "duration": float(rt), "url": url,
            "item": "nasaplus-" + x.get("slug", str(x.get("id"))), "license": "NASA+ · courtesy NASA (NASA media usage guidelines)",
            "format": "hls"})
    return out


NEXUS_MORE = [
    # ---- NASA TV (1 is NASA Live). The archive channels (10-15) match on titles: the collection is full of raw
    # ISS downlinks whose descriptions mention everything. Apollo and Moonwalks also take public domain films
    # from FedFlix and Prelinger.
    # 02-09 come from NASA+ (see NASAPLUS_RULES), 10-15 are NASA films from the Internet Archive.
    _sec("nasa", "NASA+", 2, "np-moon", "Artemis & Moon", "today · Artemis and the return to the Moon", "0xC8A45CFF", _NP, "*", nasaplus="moon"),
    _sec("nasa", "NASA+", 3, "np-humans", "Humans in Space", "astronauts and life on the ISS", "0x3E7C59FF", _NP, "*", nasaplus="humans"),
    _sec("nasa", "NASA+", 4, "np-universe", "Universe", "Webb, Hubble, Chandra and black holes", "0x534AB7FF", _NP, "*", nasaplus="universe"),
    _sec("nasa", "NASA+", 5, "np-planets", "Solar System", "planets, moons and asteroids", "0xC0502EFF", _NP, "*", nasaplus="planets"),
    _sec("nasa", "NASA+", 6, "np-earth", "Earth", "Earth science from orbit", "0x3C7A9EFF", _NP, "*", nasaplus="earth"),
    _sec("nasa", "NASA+", 7, "np-flight", "Aeronautics & Tech", "X-59, aircraft and new technology", "0x8A806FFF", _NP, "*", nasaplus="flight"),
    _sec("nasa", "NASA+", 8, "np-history", "NASA History", "Apollo, the Shuttle and the Space Age", "0xD9822BFF", _NP, "*", nasaplus="history"),
    _sec("nasa", "NASA+", 9, "np-people", "NASA People", "careers, scientists and engineers", "0x5E8C8AFF", _NP, "*", nasaplus="people"),
    _sec("nasa", "NASA", 10, "nasa-apollo", "Apollo", "1961–1975 · the Apollo programme", "0xC8A45CFF", _NASA_ANY,
         _PD_OR_NASA + 'title:(apollo) AND NOT title:(onboard OR 16mm)', perShow=2),
    _sec("nasa", "NASA", 11, "nasa-moonwalks", "Moonwalks", "1969–1972 · Apollo 12 to 17 on the Moon", "0xA39883FF", _NASA_ANY,
         _PD_OR_NASA + 'title:("apollo 12" OR "apollo 14" OR "apollo 15" OR "apollo 16" OR "apollo 17" OR "apollo-12" OR "apollo-14" OR "apollo-15" OR "apollo-16" OR "apollo-17")',
         perShow=3),
    _sec("nasa", "NASA", 12, "nasa-launch", "Shuttle Launch", "1981–2011 · Space Shuttle launches", "0xB4553CFF", _NASA,
         'title:(shuttle OR sts) AND title:(launch OR launches OR liftoff)'),
    _sec("nasa", "NASA", 13, "nasa-missions", "Shuttle Missions", "1981–2011 · crews in orbit", "0x46637FFF", _NASA,
         'title:(shuttle OR sts) AND NOT title:(launch OR launches)'),
    _sec("nasa", "NASA", 14, "nasa-science", "Shuttle Science", "experiments in orbit", "0x5E8C8AFF", _NASA,
         'title:(spacelab OR microgravity OR experiment OR experiments OR science)'),
    _sec("nasa", "NASA", 15, "nasa-station", "Space Station", "1998 – today · the ISS", "0x3E7C59FF", _NASA,
         'title:("space station" OR iss OR expedition) AND NOT title:(downlink OR inflight)'),
    # ---- European history (History tab 01-06): documentaries and newsreels from the trusted government, Prelinger,
    # newsreel and WWII collections, plus silent films up to 1929 (public domain in the US) on historical subjects only.
    # Left out: restorations/remixes with new scores, the 1927 Napoleon (Gance; restoration and score rights), and
    # 1930s European sound films whose US copyright may have been restored.
    _sec("history", "European History", 1, "eu-german", "German History", "1871–1961 · empire, war and the Wall", "0x4A4A4AFF", _HIST,
         _h('germany OR german OR germans OR prussia OR bismarck OR kaiser OR weimar OR berlin OR rhine OR ruhr OR bavaria '
            'OR munich OR nuremberg OR hamburg', '"frederick the great" OR bismarck OR prussia OR kaiser OR luther OR barbarossa'),
         maxLength=5400),
    _sec("history", "European History", 2, "eu-french", "French History", "Joan of Arc to the Liberation", "0x1F4E8CFF", _HIST,
         _h('france OR french OR paris OR normandy OR versailles OR marseille OR "de gaulle"',
            'napoleon OR "joan of arc" OR "jeanne d\'arc" OR "marie antoinette" OR "french revolution" OR "louis xiv" '
            'OR bastille OR danton OR robespierre OR "du barry" OR dubarry') + " AND NOT (title:napoleon AND year:[1925 TO 1930])",
         maxLength=9000),
    _sec("history", "European History", 3, "eu-british", "British History", "Tudors to the Blitz", "0x8C2A2AFF", _HIST,
         _h('england OR britain OR british OR london OR scotland OR wales OR coronation OR churchill OR "royal air force"',
            '"henry viii" OR "anne boleyn" OR "queen elizabeth" OR "mary queen of scots" OR "richard iii" OR tudor '
            'OR "lady jane grey" OR "nell gwyn"') + ' AND NOT title:("new britain" OR "jack london" OR "new england")',
         maxLength=9000),
    _sec("history", "European History", 4, "eu-spanish", "Spanish History", "armadas, empire and the Civil War", "0xB5651DFF", _HIST,
         _h('spain OR spanish OR madrid OR barcelona OR seville OR andalusia OR pamplona OR franco',
            'columbus OR armada OR conquistador OR conquistadors OR "isabella of castile"')
         + " AND NOT year:[1980 TO 2100] AND NOT title:(care OR feeding OR health OR counseling OR loan OR wellness OR nutrition "
           "OR safety OR smog OR diabetes OR medicare OR medicaid OR vaccine OR vaccines OR cancer OR tobacco OR pregnancy OR baby "
           "OR infant OR drug OR drugs OR alcohol OR hiv OR aids OR espanol OR cook OR \"human body\" OR winged OR insects OR disease OR milan)",   # Spanish-language US government spots
         maxLength=9000),
    _sec("history", "European History", 5, "eu-rome", "Ancient Rome", "Caesar, Nero and Pompeii", "0x6E2B5EFF", _HIST,
         _h('"ancient rome" OR roman OR romans OR pompeii OR colosseum OR rome',
            'rome OR roman OR romans OR pompeii OR caesar OR nero OR "quo vadis" OR cabiria OR cleopatra OR spartacus OR "ben-hur" OR "ben hur"')
         + " AND NOT title:(renard OR catholic OR kontrabasom OR georgia OR vts)"
         + ' AND NOT (title:("ben-hur" OR "ben hur") AND year:[1920 TO 1930])',   # the 1925 MGM uploads usually carry the 1987 score
         maxLength=9000),
    _sec("history", "European History", 6, "eu-greece", "Ancient Greece", "Troy, Athens and the Greek islands", "0x2E6E8EFF", _HIST,
         _h('greece OR greek OR athens OR acropolis OR parthenon OR sparta OR crete',
            'troy OR "helen of troy" OR odyssey OR ulysses OR greece OR greek OR athens OR sparta OR "alexander the great" OR hercules')
         + ' AND NOT title:("credit default" OR debt)', maxLength=9000),
    # ---- Aviation: films from trusted public domain sources (government, NASA, Prelinger, newsreels, the WWII
    # archive), plus uploader-tagged public domain films only up to 1963. Matched on titles.
    _sec("aviation", "Aviation", 1, "av-pioneers", "Pioneers of Flight", "1903–1930s · the first aviators", "0xC8A45CFF", _AV,
         _AV_Q + 'title:(wright OR lindbergh OR earhart OR barnstorm OR barnstormers OR biplane OR pioneer OR pioneers OR bleriot OR "early aviation") '
         'AND title:(flight OR flying OR flyers OR aviation OR plane OR airplane OR aviator OR aviators OR brothers OR trail OR air)', perShow=2),
    _sec("aviation", "Aviation", 2, "av-airships", "Airships and Zeppelins", "zeppelins, blimps and balloons", "0x7A7A52FF", _AV,
         _AV_Q + 'title:(zeppelin OR zeppelins OR airship OR airships OR blimp OR blimps OR dirigible OR hindenburg OR "hot air balloon" OR balloonists) '
         'AND NOT title:(pterodactyls OR "led zeppelin")'),
    _sec("aviation", "Aviation", 3, "av-bombers", "Bombers 1939–45", "Flying Fortresses, B-24s and B-29s", "0xB4553CFF", _AV,
         _AV_Q + 'title:(bomber OR bombers OR b-17 OR b-29 OR b-24 OR "flying fortress" OR bombing OR "bomb group")', years=[1939, 1946]),
    _sec("aviation", "Aviation", 4, "av-fighters", "Fighters 1939–45", "Spitfires, Mustangs and Zeros", "0x46637FFF", _AV,
         _AV_Q + 'title:(fighter OR fighters OR spitfire OR mustang OR p-51 OR p-47 OR p-38 OR hellcat OR thunderbolt OR corsair OR zero OR "fighter command") '
         'AND NOT title:(food OR "freedom fighters" OR "fighting men")', years=[1939, 1946]),
    _sec("aviation", "Aviation", 5, "av-newsreel", "Wings Newsreel", "1930s–1960s · flying in the news", "0xD9822BFF", _AV_NEWS,
         'title:(plane OR planes OR airplane OR air OR jet OR jets OR flight OR flyer OR flyers OR flying OR airline OR pilot OR pilots '
         'OR helicopter OR aviation OR airport OR bomber OR glider)', perShow=2),
    _sec("aviation", "Aviation", 6, "av-jetage", "Jet Age", "1946–1975 · supersonic and the Cold War", "0x2F5DA8FF", _AV,
         _AV_Q + 'title:(jet OR jets OR supersonic OR "sound barrier" OR sabre OR b-52 OR b-47 OR b-58 OR "strategic air command" OR "air defense" OR concorde)',
         years=[1946, 1975]),
    _sec("aviation", "Aviation", 7, "av-xplanes", "X-Planes", "X-1, X-15 and the lifting bodies", "0xE8B730FF", _AV,
         _AV_Q + 'title:("x-15" OR "x-1" OR "lifting body" OR "lifting bodies" OR "rocket plane" OR "bell x" OR "research airplane" OR "research aircraft" OR "x-planes") AND NOT title:(submarine OR navy)',
         perShow=2),
    _sec("aviation", "Aviation", 8, "av-naval", "Naval Aviation", "carriers, catapults and deck landings", "0x3C7A9EFF", _AV,
         _AV_Q + '(title:(carrier OR navy OR naval OR marine) AND title:(aircraft OR air OR plane OR planes OR pilot OR pilots OR flight OR jet OR jets OR aviation OR helicopter OR helicopters))'),
    _sec("aviation", "Aviation", 9, "av-airforce", "Air Force Films", "the US Air Force on film", "0x534AB7FF", _AV,
         _AV_Q + 'title:(usaf OR "air force" OR "army air forces" OR "air corps" OR "army air force")'),
    _sec("aviation", "Aviation", 10, "av-helicopters", "Helicopters", "rotorcraft and helicopter flying", "0x3E7C59FF", _AV,
         _AV_Q + 'title:(helicopter OR helicopters OR autogiro OR sikorsky OR rotorcraft OR "rotary wing")'),
    _sec("aviation", "Aviation", 11, "av-airlines", "Airlines and Airports", "air travel and the airport", "0x5E8C8AFF", _AV,
         _AV_Q + 'title:(airline OR airlines OR airliner OR airliners OR "air travel" OR airport OR airports OR stewardess OR "air passenger")'),
    _sec("aviation", "Aviation", 12, "av-pilotschool", "Pilot School", "training films for pilots", "0xA39883FF", _AV,
         _AV_Q + '(collection:FedFlix OR collection:usgovfilms OR collection:prelinger) AND title:(pilot OR pilots OR "flight training" '
         'OR "flight instruction" OR "learn to fly" OR "air navigation" OR navigation OR instrument OR "flight safety") '
         'AND NOT title:(space OR tv OR television OR "failed tv")'),
    _sec("aviation", "Aviation", 13, "av-airshows", "Air Shows and Racing", "air races, stunts and display teams", "0xD4537EFF", _AV,
         _AV_Q + 'title:("air show" OR airshow OR "air shows" OR aerobatic OR aerobatics OR "air race" OR "air races" OR "air racing" '
         'OR "blue angels" OR thunderbirds OR barnstorming OR "stunt flying")', perShow=2),
    _sec("aviation", "Aviation", 14, "av-safety", "Air Traffic and Safety", "controllers, the FAA and safe flying", "0xC0502EFF", _AV,
         _AV_Q + 'title:("air safety" OR faa OR "air traffic" OR "aircraft accident" OR "airport safety" OR "aviation safety" OR "air traffic control" OR "air traffic controllers")',
         perShow=2),
    _sec("aviation", "Aviation", 15, "av-history", "Aviation History", "the story of flight", "0x8A806FFF", _AV,
         "(" + _AV_TRUST + " OR licenseurl:*creativecommons*) AND NOT title:(trailer OR game OR simulator) AND "
         'title:("history of aviation" OR "history of flight" OR "story of flight" OR "conquest of the air" OR "age of flight" '
         'OR "century of flight" OR "aviation history" OR "naval aviation" OR "story of aviation" OR "wings of man")', perShow=2),
    # ---- Architecture: Bauhaus-era avant-garde films (to 1930, public domain in the US) picked one silent upload each,
    # because the other uploads carry modern recorded scores; plus Prelinger and US government films on cities,
    # housing, design, big structures and landmarks.
    _sec("architecture", "Architecture", 1, "arc-bauhaus", "Bauhaus & Avant-Garde", "1921–1930 · Moholy-Nagy, Richter, Ruttmann", "0xC8362BFF", _ARC,
         "identifier:(" + " OR ".join(_ARC_AVANT + _ARC_CITYSYM) + ")", maxLength=5400),
    _sec("architecture", "Architecture", 2, "arc-cities", "City Symphonies", "the modern city on film", "0x4A4A4AFF", _ARC,
         "identifier:(" + " OR ".join(_ARC_CITYSYM) + ") OR (collection:prelinger AND title:(city OR cities OR town OR towns OR urban "
         'OR planning OR "world\'s fair" OR suburb OR suburbs OR "new york" OR skyline OR metropolis)' + _ARC_NOT
         + " AND NOT title:(telephone OR ant OR hope OR \"two cities\" OR bee OR dial OR children OR tippy OR explosion OR sleeps OR christmas OR neighbors))", maxLength=5400),
    _sec("architecture", "Architecture", 3, "arc-home", "Home and Design", "houses, kitchens and modern living", "0x1F6E8CFF", _ARC,
         "collection:prelinger AND title:(house OR houses OR housing OR homes OR kitchen OR kitchens OR design OR prefab OR furniture "
         'OR "modern living" OR interior OR interiors OR dreaming OR levittown OR "home builders" OR architecture OR "dream house")'
         + _ARC_NOT + " AND NOT title:(coffee OR safety OR friendship OR fire OR burglar OR economics OR fly OR guest OR puppies OR school OR peace OR correction OR eggs OR \"grand design\" OR \"live in\")"),
    _sec("architecture", "Architecture", 4, "arc-building", "Building Big", "bridges, dams, towers and tunnels", "0xD9A21BFF", _ARC,
         "(collection:prelinger OR collection:universal_newsreels "
         "OR (collection:stock_footage AND licenseurl:*publicdomain*)) AND title:(bridge OR bridges OR skyscraper OR skyscrapers "
         'OR dam OR dams OR "empire state" OR tower OR towers OR tunnel OR tunnels OR "building the" OR construction OR steel OR girder)'
         + _ARC_NOT + " AND NOT title:(\"human bridge\" OR highway OR road OR roads OR safety OR navy OR army OR bridgeport OR electricity OR rectifier OR rectifiers OR circuit OR circuits OR chronoscope OR \"armed forces\" OR \"steel ring\" OR management OR \"hot strip\" OR guards OR borax OR shipyard OR korean OR infantry OR bomber OR liberator OR fighting OR fight OR ford OR \"pole line\" OR \"telephone line\" OR metric OR repair OR mgb OR \"daisy cutter\")"),
    _sec("architecture", "Architecture", 5, "arc-landmarks", "Landmarks", "historic buildings and their restoration", "0x6B6B5EFF", _ARC,
         "(collection:FedFlix OR collection:usgovfilms OR collection:prelinger) AND title:(architecture OR architectural OR architect "
         'OR "historic preservation" OR landmark OR landmarks OR courthouse OR "capitol dome" OR cathedral OR "monument reborn" '
         'OR "national register" OR "historic buildings" OR "poem in marble" OR "american classic")'
         + _ARC_NOT + " AND NOT title:(reagan OR nixon OR president OR \"photo op\" OR congress OR hearing OR moore OR \"capitol hill\" OR committee OR antitrust OR grid OR cybersecurity OR defense OR \"g-20\")"),
]

# The guide tabs after ARD Live, in order: (section id, tab title, subtitle). The Internet Archive tech channels are "ia".
# Channels taken out of the guide; server.py drops them from saved configs.
NEXUS_REMOVED = {"nasa-mercury", "nasa-gemini", "nasa-onboard", "nasa-apollo11", "nasa-skylab", "nasa-hubble", "nasa-mars", "nasa-flight"}

NEXUS_SECTIONS = [
    ("ia", "COMPUTERS", "COMPUTER AND TECH TV  ·  1980s – 2010s  ·  {n} CHANNELS  ·  INTERNET ARCHIVE"),
    ("nasa", "NASA TV", "NASA+, NASA FILMS AND NASA LIVE  ·  1958 – TODAY  ·  {n} CHANNELS  ·  COURTESY NASA"),
    ("history", "HISTORY", "EUROPEAN HISTORY  ·  ANTIQUITY TO THE COLD WAR  ·  {n} CHANNELS  ·  PUBLIC DOMAIN"),
    ("aviation", "AVIATION", "AVIATION FILMS  ·  1909 – 1970s  ·  {n} CHANNELS  ·  PUBLIC DOMAIN"),
    ("architecture", "ARCHITECTURE", "ARCHITECTURE AND DESIGN  ·  BAUHAUS ERA TO MID-CENTURY  ·  {n} CHANNELS  ·  PUBLIC DOMAIN"),
]
NEXUS_MORE.sort(key=lambda c: ([x[0] for x in NEXUS_SECTIONS].index(c["section"]), c["number"]))
NEXUS_CHANNELS = NEXUS_CHANNELS + NEXUS_MORE

# NEXUS Radio: twenty stations built from 1980s and 1990s broadcasts in the Internet Archive
# "Old Time Radio" collection (archive.org/details/oldtimeradio). Each station groups series by
# title; music stations sit on the FM dial, talk on AM. Streamed from archive.org, no ads.
RADIO_YEARS = "(year:[1980 TO 1999] OR date:[1980-01-01 TO 1999-12-31])"
RADIO_CHANNELS = [
    # ---- music (FM)
    {"id": "tuna", "number": 1, "name": "Charlie Tuna", "band": "FM", "freq": "88.3", "kind": "music",
     "tagline": "Top 40 radio on AFRTS", "titles": ["Charlie Tuna"]},
    {"id": "wolfman", "number": 2, "name": "Wolfman Jack", "band": "FM", "freq": "90.1", "kind": "music",
     "tagline": "Rock & soul on American Forces Radio", "titles": ["American Forces Vietnam Network", "Wolfman Jack"]},
    {"id": "wfuv", "number": 3, "name": "WFUV Big Broadcast", "band": "FM", "freq": "90.7", "kind": "music",
     "tagline": "Big band, crooners & classic radio", "titles": ["WFUV"]},
    {"id": "kteq", "number": 4, "name": "KTEQ College FM", "band": "FM", "freq": "91.3", "kind": "music",
     "tagline": "Early-90s college radio", "titles": ["KTEQ-FM"]},
    {"id": "wave", "number": 5, "name": "The Wave", "band": "FM", "freq": "94.7", "kind": "music",
     "tagline": "Smooth jazz & station airchecks", "titles": ["Station Aircheck Archives", "Smooth Jazz Airchecks"]},
    {"id": "upstate", "number": 6, "name": "Upstate Hits", "band": "FM", "freq": "96.5", "kind": "music",
     "tagline": "Upstate New York airchecks, 1989", "titles": ["Upstate NY Airchecks"]},
    {"id": "country", "number": 7, "name": "Country Express", "band": "FM", "freq": "98.1", "kind": "music",
     "tagline": "Country music & the Louisiana Hayride", "titles": ["USA Country Express", "Louisiana Hayride", "Matt Monro"]},
    {"id": "concert", "number": 8, "name": "Concert Hall", "band": "FM", "freq": "102.5", "kind": "music",
     "tagline": "Symphony & new music from listener radio", "titles": ["Boston Symphony", "KPFA", "KPFK", "Compact Classics", "KOOP", "KZSU"]},
    {"id": "nostalgia", "number": 9, "name": "Golden Days", "band": "FM", "freq": "105.9", "kind": "music",
     "tagline": "Nostalgia DJs spin the golden age", "titles": ["Bud Carey", "Golden Days of Radio", "Same Time, Same Station",
                                                              "Glowing Dial", "When Radio Was", "Radio Classics", "Sunday Matinee"]},
    # ---- talk (AM)
    {"id": "wnbc", "number": 10, "name": "WNBC 66", "band": "AM", "freq": "660", "kind": "talk",
     "tagline": "Morning radio from New York", "titles": ["WNBC", "The Joy Boys", "Steve Allen Show", "Harvey Brinkle"]},
    {"id": "mutual", "number": 11, "name": "Mutual Theater", "band": "AM", "freq": "710", "kind": "talk",
     "tagline": "Mutual Radio Theater, 1980", "titles": ["Mutual Radio Theater"]},
    {"id": "artbell", "number": 12, "name": "Art Bell", "band": "AM", "freq": "720", "kind": "talk",
     "tagline": "Late-night talk from the high desert", "titles": ["Art Bell"]},
    {"id": "harvey", "number": 13, "name": "Paul Harvey", "band": "AM", "freq": "890", "kind": "talk",
     "tagline": "News, and the rest of the story", "titles": ["Paul Harvey"], "minLength": 60},
    {"id": "interviews", "number": 14, "name": "Talk Back", "band": "AM", "freq": "950", "kind": "talk",
     "tagline": "Interviews with radio's legends", "titles": ["Chuck Schaden Interviews", "Dave Siegel Interviews",
                                                             "John Dunning Interviews", "Bob Elson Interviews", "The American Showmen"]},
    {"id": "news", "number": 15, "name": "Newsline", "band": "AM", "freq": "1010", "kind": "talk",
     "tagline": "Speeches & headlines of the 80s", "titles": ["Ronald Reagan", "Historical News Radio", "History",
                                                              "All Things Considered", "Border Radio"]},
    {"id": "bradbury", "number": 16, "name": "Bradbury Hour", "band": "AM", "freq": "1150", "kind": "talk",
     "tagline": "Ray Bradbury on the radio", "titles": ["Ray Bradbury", "Bradbury Thirteen"]},
    {"id": "comedy", "number": 17, "name": "Laugh Line", "band": "AM", "freq": "1210", "kind": "talk",
     "tagline": "Bob & Ray, Dr. Science & BBC comedy", "titles": ["Ask Dr. Science", "In a Nutshell", "Bob and Ray", "Bob & Ray",
                                                                 "BBC Radio Comedy", "Mel Blanc Show", "Funny You Should Ask"], "minLength": 60},
    {"id": "mystery", "number": 18, "name": "Night Shadows", "band": "AM", "freq": "1340", "kind": "talk",
     "tagline": "Mystery & horror after midnight", "titles": ["Cape Cod Radio Mystery Theater", "Midnight", "Chet Chetter",
                                                              "Haunting Tales", "Black Museum", "Hayward Sanitarium", "BBC Radio horror"]},
    {"id": "scifi", "number": 19, "name": "Deep Space", "band": "AM", "freq": "1440", "kind": "talk",
     "tagline": "Science-fiction radio drama", "titles": ["A Canticle for Liebowitz", "Seeing Ear Theater", "Sci-Fi Radio",
                                                         "Blake's 7", "Doctor Who", "War Of The Worlds", "Moon Over Morocco"]},
    {"id": "sports", "number": 20, "name": "Sports Desk", "band": "AM", "freq": "1500", "kind": "talk",
     "tagline": "Big games & the Kentucky Derby", "titles": ["Horse Racing", "Football Games"], "minLength": 60},
]


def is_live(ch):
    """A live-stream station (source "stream"): the Roku plays the broadcaster's own stream directly, so there
    is no Internet Archive line-up, no CDN relay and nothing recorded. Kept in db.json only (personal use)."""
    return bool(ch) and ch.get("source") == "stream" and bool(ch.get("streamUrl"))


def default_config(channels=None):
    return {"channels": [dict(c, enabled=True, pin=[], exclude=[]) for c in (channels or DEFAULT_CHANNELS)]}


def _cc_name(lic):
    """'https://creativecommons.org/licenses/by-sa/4.0/' -> 'CC BY-SA 4.0'"""
    m = re.search(r"licenses/([a-z-]+)/([\d.]+)", lic or "")
    if m:
        return f"CC {m.group(1).upper()} {m.group(2)}"
    return "public domain" if "publicdomain" in (lic or "") else "Creative Commons"


def _parse_length(v):
    if v is None:
        return 0.0
    s = str(v).strip()
    try:
        if ":" in s:
            secs = 0.0
            for p in s.split(":"):
                secs = secs * 60 + float(p)
            return secs
        return float(s)
    except ValueError:
        return 0.0


def _clean_title(name, item_title):
    """'TheCaseoftheBelligerentGhost' / 'enter_the_lone_ranger_512kb' -> readable titles."""
    base = os.path.splitext(os.path.basename(name))[0]
    base = re.sub(r"([._ -]?(ia|512kb|h264|mpeg4|sd|hq|dvd|xvid|divx))+$", "", base, flags=re.I)
    base = re.sub(r"[_.]+", " ", base)
    base = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", base)                    # split CamelCase
    base = re.sub(r"(?<=[a-z])(of|the|and|in|on|at|to|a)(?=[A-Z])", r" \1 ", base)
    base = re.sub(r"(?<=[a-z])(of|in|on|at|and|to)the(?=\s|$)", r" \1 the", base)   # 'Caseofthe' -> 'Case of the'
    base = re.sub(r"\s+", " ", base).strip(" -")
    if base and (base.islower() or base.isupper()):
        small = {"a", "an", "and", "at", "for", "in", "of", "on", "or", "the", "to", "vs"}
        words = base.lower().split(" ")
        base = " ".join(w if (i and w in small) else w[:1].upper() + w[1:] for i, w in enumerate(words))
    base = re.sub(r"\bs(\d{1,2})\s?e(\d{1,3})\b", lambda m: f"S{int(m.group(1)):02d}E{int(m.group(2)):02d}", base, flags=re.I)
    return base if len(base) > 3 else item_title


def _tidy(t):
    """'Diggnation--0003--2005-07-15--small' -> 'Diggnation 0003 2005-07-15'; leaves real titles alone.
    File-name titles ('Apollo-11_Onboard-Film-Mags_HKGFDEB.mp4') become 'Apollo 11 Onboard Film Mags'."""
    t = re.sub(r"--(small|large|hd\d+p\d*|sd|h264.*)$", "", str(t), flags=re.I)
    t = re.sub(r"\s*\.(mp4|mov|m4v|mpg|mpeg|avi|wmv|mxf)$", "", t, flags=re.I)     # file extensions in titles
    if " " not in t and "_" in t:
        t = re.sub(r"_[A-Z0-9]{6,}$", "", t)                              # trailing upload hash
        t = re.sub(r"(?<=[A-Za-z0-9])-(?=[A-Za-z])|(?<=[A-Za-z])-(?=[0-9])", " ", t.replace("_", " "))
        t = re.sub(r"\s+", " ", t).strip()
    return re.sub(r"\s*--\s*", " · ", t).strip() or str(t)


class FastEngine:
    def __init__(self, db, https_get, cache_path, key="fast", defaults=None, live_key=None):
        self.key = key
        self.live_key = live_key      # Radio: live-stream stations kept apart in db.data[live_key]["stations"]
        self.defaults = defaults or DEFAULT_CHANNELS
        self.db = db
        self.https_get = https_get
        self.cache_path = cache_path
        self.lock = threading.RLock()
        self.building = set()
        self.errors = {}
        self.pools = {}
        if os.path.exists(cache_path):
            try:
                with open(cache_path, encoding="utf-8") as f:
                    self.pools = json.load(f)
            except (OSError, json.JSONDecodeError):
                self.pools = {}
        self._schedules = {}

    # ------------------------------------------------------------------ config
    def channels(self):
        """Live stations first (their own list, personal use), then the archive stations."""
        cfg = self.db.data.setdefault(self.key, default_config(self.defaults))
        out = sorted([c for c in cfg["channels"] if c.get("enabled", True) and not is_live(c)], key=lambda c: c.get("number", 99))
        if self.live_key:
            live = self.db.data.setdefault(self.live_key, {"stations": []})["stations"]
            live = [dict(c, source="stream") for c in live if c.get("enabled", True) and c.get("streamUrl")]
            out = sorted(live + out, key=lambda c: c.get("number", 99))
        return out

    def channel(self, cid):
        return next((c for c in self.channels() if c["id"] == cid), None)

    # ------------------------------------------------------------------ archive.org
    def _get_json(self, url):
        with self.https_get(url, timeout=25, headers={"User-Agent": UA, "Accept": "application/json"}) as r:
            return json.loads(r.read().decode("utf-8", "replace"))

    def _query(self, ch):
        if ch.get("nasaplus"):
            return f"nasaplus:{ch['nasaplus']}#1"
        if ch.get("feed"):
            return f"feed:{ch['feed']}#{int(ch.get('feedCount', 10))}"
        if ch.get("recordings"):
            return "recordings:" + ",".join(ch["recordings"])
        if ch.get("titles"):
            names = " OR ".join('title:("' + t.replace('"', '') + '")' for t in ch["titles"])
            return f"collection:oldtimeradio AND {RADIO_YEARS} AND ({names})"
        cols = ch.get("collections")
        cols = " OR ".join(f"collection:{c}" for c in (cols if cols is not None else ["classic_tv"]))
        lic = {"cc": " AND " + LICENSE_CC_ANY, "collection": ""}.get(ch.get("licence"), " AND " + LICENSE_FILTER)
        q = (f"({cols}) AND " if cols else "") + f"mediatype:movies{lic}"
        if ch.get("years"):
            lo, hi = ch["years"]
            q += f" AND (date:[{lo}-01-01 TO {hi}-12-31] OR year:[{lo} TO {hi}])"
        if ch.get("excludePrefix"):
            q += f" AND NOT identifier:{ch['excludePrefix']}*"     # e.g. Arabic-subtitled duplicates
        if ch.get("query") and ch["query"] != "*":
            q += f" AND ({ch['query']})"
        return q

    def _search(self, ch, rows=150):
        params = urllib.parse.urlencode([("q", self._query(ch)), ("fl[]", "identifier"), ("fl[]", "title"),
                                         ("fl[]", "licenseurl"), ("rows", str(rows)), ("sort[]", "downloads desc"),
                                         ("output", "json")])
        unsorted = urllib.parse.urlencode([(k, v) for k, v in urllib.parse.parse_qsl(params) if k != "sort[]"])
        for attempt in range(4):              # the Archive's search now and then answers "BACKEND_ERROR",
            q = unsorted if attempt == 3 else params      # mostly on big sorted queries: the last try drops the sort
            res = self._get_json("https://archive.org/advancedsearch.php?" + q)
            if "response" in res:
                break
            time.sleep(3 + 4 * attempt)
        else:
            raise RuntimeError(res.get("error") or "Internet Archive search failed")
        docs = res["response"]["docs"]
        exclude = set(ch.get("exclude") or [])
        return [d for d in docs if d["identifier"] not in exclude]

    def _nasaplus(self):
        """The NASA+ catalogue sorted into channels, fetched at most every NASAPLUS_TTL seconds."""
        with self.lock:
            hit = getattr(self, "_np_cache", None)
            if hit and time.time() - hit[0] < NASAPLUS_TTL:
                return hit[1]
        videos, page = [], 1
        while True:
            batch = self._get_json(NASAPLUS_API + f"video?per_page=100&page={page}&_fields=id,slug,title,date,meta,topic,series")
            videos += batch
            if len(batch) < 100 or page >= 30:
                break
            page += 1
        names = {}
        for tax in ("topic", "series"):
            rows = []
            for pg in range(1, 6):
                b = self._get_json(NASAPLUS_API + f"{tax}?per_page=100&page={pg}&_fields=id,name")
                rows += b
                if len(b) < 100:
                    break
            names[tax] = {r["id"]: html.unescape(r["name"]) for r in rows}
        sorted_ = nasaplus_sort(videos, names["topic"], names["series"])
        with self.lock:
            self._np_cache = (time.time(), sorted_)
        return sorted_

    def _resolve_item(self, ident, ch):
        """Playable MP4 programmes inside one archive item (series items hold many episodes)."""
        meta = self._get_json(f"https://archive.org/metadata/{urllib.parse.quote(ident)}")
        md = meta.get("metadata", {})
        lic = md.get("licenseurl", "")
        if isinstance(lic, list):
            lic = lic[0] if lic else ""
        mode = ch.get("licence")
        if mode == "cc":
            if "publicdomain" not in lic and "creativecommons" not in lic:
                return []                                     # double-check the licence on the item itself
        elif mode != "collection" and (("publicdomain" not in lic and "creativecommons" not in lic) or "-nc" in lic):
            return []
        if not lic and mode == "collection":
            lic = "Internet Archive collection (stream only)"
        item_title = md.get("title") if isinstance(md.get("title"), str) else ident
        files = [f for f in meta.get("files", []) if f.get("name", "").lower().endswith(".mp4")]
        # group derivatives of the same source, keep the best format
        best = {}
        for f in files:
            key = re.sub(r"(\.ia|\.512kb|_512kb)?\.mp4$", "", f["name"], flags=re.I).lower()
            rank = PREFERRED_FORMATS.index(f.get("format")) if f.get("format") in PREFERRED_FORMATS else 99
            if key not in best or rank < best[key][0]:
                best[key] = (rank, f)
        out = []
        # Nexus TV: one episode per item -> the item title is the episode name, the guide shows "Series · year"
        series = ch.get("series")
        year = str(md.get("date") or md.get("year") or "")[:4]
        single = len([1 for r, _ in best.values() if r != 99]) == 1
        for rank, f in best.values():
            length = _parse_length(f.get("length"))
            if rank == 99 or not (ch.get("minLength", 300) <= length <= ch.get("maxLength", 7200)):
                continue
            title = f.get("title") or _clean_title(f["name"], item_title)
            stem = re.sub(r"(\.ia|\.512kb|_512kb)?\.mp4$", "", f["name"], flags=re.I)
            if not f.get("title") and re.sub(r"\W", "", stem).lower() == re.sub(r"\W", "", ident).lower():
                title = item_title                            # the file is only named after the identifier
            show = item_title
            if series:
                if single:
                    title = item_title
                show = series + (f" · {year}" if year.isdigit() else "")
                creator = md.get("creator")
                creator = creator[0] if isinstance(creator, list) and creator else creator
                if ch.get("credit") and isinstance(creator, str) and creator.strip():
                    show = f"by {creator.strip()}" + (f" · {year}" if year.isdigit() else "") + "  ·  " + _cc_name(lic)
            out.append({
                "title": _tidy(title)[:90],
                "show": show[:90],
                "duration": round(length, 1),
                "url": f"https://archive.org/download/{urllib.parse.quote(ident)}/{urllib.parse.quote(f['name'])}",
                "item": ident,
                "license": lic,
                "format": f.get("format", ""),
            })
        out.sort(key=lambda p: p["title"])
        return out

    def _resolve_recording(self, ident, ch):
        """One TV News Archive recording -> consecutive 30-minute blocks of the same public MP4."""
        meta = self._get_json(f"https://archive.org/metadata/{urllib.parse.quote(ident)}")
        md = meta.get("metadata", {})
        files = [f for f in meta.get("files", []) if f.get("name", "").lower().endswith(".mp4") and not f.get("private")]
        if not files:
            return []                                         # recording is no longer public
        f = files[0]
        length = _parse_length(f.get("length"))
        if length < 60:
            return []
        when = ""
        m = re.search(r":\s*([A-Z][a-z]{2})[a-z]* (\d+), (\d{4})", md.get("title", "") if isinstance(md.get("title"), str) else "")
        if m:
            when = f"Recorded {m.group(2)} {m.group(1)} {m.group(3)}"
        n = max(1, int(round(length / WORLDTV_PART)))
        part = length / n
        url = f"https://archive.org/download/{urllib.parse.quote(ident)}/{urllib.parse.quote(f['name'])}"
        out = []
        for k in range(n):
            title = ch.get("show") or ch["name"]
            if n > 1:
                title += f" {k + 1}/{n}"
            out.append({"title": title[:90], "show": when or ch["name"], "duration": round(part, 1),
                        "seek": round(k * part, 1), "fileDuration": round(length, 1), "url": url, "item": ident,
                        "license": "Internet Archive TV News Archive (stream only)", "format": f.get("format", "")})
        return out

    def build_pool(self, ch, force=False):
        if is_live(ch):
            return
        cid = ch["id"]
        with self.lock:
            cached = self.pools.get(cid)
            ttl = FEED_TTL if ch.get("feed") else POOL_TTL
            fresh = cached and time.time() - cached.get("fetched", 0) < ttl and cached.get("query") == self._query(ch)
            if (fresh and not force) or cid in self.building:
                return
            self.building.add(cid)
        try:
            if ch.get("feed"):
                programs = self._resolve_feed(ch)
                with self.lock:
                    self.pools[cid] = {"fetched": time.time(), "query": self._query(ch), "programs": programs}
                    if programs:
                        self.errors.pop(cid, None)
                    else:
                        self.errors[cid] = "the feed has no playable episodes"
                    self._schedules = {k: v for k, v in self._schedules.items() if not k.startswith(cid + "|")}
                    self._save()
                return
            if ch.get("nasaplus"):
                programs = self._nasaplus().get(ch["nasaplus"], [])
                with self.lock:
                    self.pools[cid] = {"fetched": time.time(), "query": self._query(ch), "programs": programs}
                    if programs:
                        self.errors.pop(cid, None)
                    else:
                        self.errors[cid] = "NASA+ has no videos for this channel"
                    self._schedules = {k: v for k, v in self._schedules.items() if not k.startswith(cid + "|")}
                    self._save()
                return
            if ch.get("recordings"):
                programs = []
                for ident in ch["recordings"]:
                    try:
                        programs.extend(self._resolve_recording(ident, ch))
                    except Exception as e:  # noqa: BLE001
                        print(f"[{self.key}] {cid} {ident}: {e}")
                with self.lock:
                    self.pools[cid] = {"fetched": time.time(), "query": self._query(ch), "programs": programs}
                    if programs:
                        self.errors.pop(cid, None)
                    else:
                        self.errors[cid] = "recording not available"
                    self._schedules = {k: v for k, v in self._schedules.items() if not k.startswith(cid + "|")}
                    self._save()
                return
            docs = self._search(ch)
            rng = random.Random(f"{cid}-{datetime.now():%Y-%W}")
            pins = [d for d in docs if d["identifier"] in set(ch.get("pin") or [])]
            pins += [{"identifier": p} for p in (ch.get("pin") or []) if p not in {d["identifier"] for d in docs}]
            rest = [d for d in docs if d not in pins]
            rng.shuffle(rest)
            chosen = (pins + rest)[:int(ch.get("items", 14))]
            programs = []
            with ThreadPoolExecutor(6) as ex:
                for res in ex.map(lambda d: self._safe_resolve(d["identifier"], ch), chosen):
                    # cap episodes per show so one long series doesn't take over the channel
                    rng.shuffle(res)
                    programs.extend(res[:int(ch.get("perShow", 12))])
            with self.lock:
                self.pools[cid] = {"fetched": time.time(), "query": self._query(ch), "programs": programs}
                self.errors.pop(cid, None)
                self._schedules = {k: v for k, v in self._schedules.items() if not k.startswith(cid + "|")}
                self._save()
        except Exception as e:  # noqa: BLE001
            self.errors[cid] = str(e)
            print(f"[{self.key}] {cid}: {e}")
        finally:
            with self.lock:
                self.building.discard(cid)

    def _resolve_audio(self, ident, ch):
        """MP3 programmes of one Old Time Radio item (some items hold several parts)."""
        meta = self._get_json(f"https://archive.org/metadata/{urllib.parse.quote(ident)}")
        md = meta.get("metadata", {})
        raw = md.get("title") or ident
        raw = raw[0] if isinstance(raw, list) else str(raw)
        date = str(md.get("date") or "")[:10]
        show, title = ch["name"], raw
        m = re.match(r"(.+?) ((19[89]\d)-\d\d-\d\d)\s*(.*)", raw)
        if m:
            show, date, title = m.group(1), m.group(2), (m.group(4) or m.group(1))
        lic = md.get("licenseurl", "")
        lic = (lic[0] if lic else "") if isinstance(lic, list) else lic
        files = [f for f in meta.get("files", []) if f.get("format") in ("VBR MP3", "MP3", "128Kbps MP3", "64Kbps MP3")
                 and not f.get("private")]
        best = {}
        for f in files:                                   # one MP3 per source recording
            key = re.sub(r"(_vbr|_64kb|_128kb)?\.mp3$", "", f["name"], flags=re.I).lower()
            if key not in best or f.get("format") == "VBR MP3":
                best[key] = f
        parts = sorted(best.values(), key=lambda f: f["name"])
        out = []
        for k, f in enumerate(parts):
            length = _parse_length(f.get("length"))
            if not (ch.get("minLength", 240) <= length <= ch.get("maxLength", 4 * 3600)):
                continue
            t = title if len(parts) == 1 else f"{title} · Part {k + 1}"
            out.append({"title": t[:90], "show": show[:60], "date": date, "duration": round(length, 1),
                        "url": f"https://archive.org/download/{urllib.parse.quote(ident)}/{urllib.parse.quote(f['name'])}",
                        "item": ident, "license": lic, "format": "mp3"})
        return out

    def _resolve_feed(self, ch):
        """The newest feedCount episodes of a podcast RSS feed, newest first. The audio stays on the publisher's
        own podcast host and is streamed from there; nothing is copied to the CDN."""
        with self.https_get(ch["feed"], timeout=25, headers={"User-Agent": UA, "Accept": "application/rss+xml, application/xml"}) as r:
            root = ET.fromstring(r.read())
        chan = root.find("channel")
        show = (chan.findtext("title") or ch["name"]).strip() if chan is not None else ch["name"]
        rights = (chan.findtext("copyright") or "").strip() if chan is not None else ""
        items = []
        for it in (chan.findall("item") if chan is not None else []):
            enc = it.find("enclosure")
            if enc is None or not (enc.get("url") or "").startswith("http") or "audio" not in (enc.get("type") or "audio"):
                continue
            try:
                when = datetime.strptime((it.findtext("pubDate") or "").strip()[:25], "%a, %d %b %Y %H:%M:%S")
            except ValueError:
                when = None
            items.append((when, it, enc.get("url")))
        items.sort(key=lambda x: x[0] or datetime.min, reverse=True)       # newest first, whatever the feed's order
        out = []
        for when, it, url in items[:int(ch.get("feedCount", 10))]:
            raw = re.sub(r"\s+", " ", html.unescape(it.findtext("title") or "")).strip()
            # "Thursday, December 3, 2026 — Native Playlist: ..." -> "Native Playlist: ..." (the date is shown apart)
            topic = re.split(r"\s+[\u2013\u2014-]\s+", raw, maxsplit=1)
            title = topic[1] if len(topic) == 2 and re.search(r"\d{4}$", topic[0]) else raw
            length = _parse_length(it.findtext(ITUNES + "duration")) or 3600.0
            out.append({"title": title[:90], "show": show[:60], "date": when.strftime("%Y-%m-%d") if when else "",
                        "duration": round(length, 1), "url": url,
                        "item": re.sub(r"\.mp3$", "", url.rsplit("/", 1)[-1].split("?")[0], flags=re.I)[:60] or url[-40:],
                        "license": rights or "streamed from the publisher's podcast feed", "format": "mp3",
                        "episode": True})
        return out

    def episode_after(self, cid, item):
        """On-demand feed stations: the episode to play after `item` (the newest when item is empty or unknown;
        after the oldest it starts again from the newest)."""
        with self.lock:
            progs = (self.pools.get(cid) or {}).get("programs") or []
        if not progs:
            return None, None
        i = next((k for k, p in enumerate(progs) if p["item"] == item), -1) + 1 if item else 0
        cur = progs[i % len(progs)]
        return cur, progs[(i + 1) % len(progs)]

    def allowed(self, url):
        """Only stream URLs that belong to a built pool (used by the CDN audio relay)."""
        with self.lock:
            return any(p["url"] == url for pool in self.pools.values() for p in pool.get("programs") or [])

    def _safe_resolve(self, ident, ch):
        try:
            if ch.get("titles"):
                return self._resolve_audio(ident, ch)
            return self._resolve_item(ident, ch)
        except Exception:  # noqa: BLE001
            return []

    def _save(self):
        tmp = self.cache_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.pools, f)
        os.replace(tmp, self.cache_path)

    def warm(self, force=False):
        """Build missing/stale pools in the background."""
        def run():
            for ch in self.channels():
                self.build_pool(ch, force)
        threading.Thread(target=run, daemon=True).start()

    def refresh(self, cid=None):
        targets = [self.channel(cid)] if cid else self.channels()
        def run():
            for ch in targets:
                if ch:
                    self.build_pool(ch, force=True)
        threading.Thread(target=run, daemon=True).start()

    # ------------------------------------------------------------------ schedule
    def schedule(self, cid, day):
        """Deterministic line-up for one local day: list of programmes with start/end epoch seconds."""
        key = f"{cid}|{day:%Y-%m-%d}"
        with self.lock:
            if key in self._schedules:
                return self._schedules[key]
            pool = (self.pools.get(cid) or {}).get("programs") or []
        if not pool:
            return []
        start = datetime(day.year, day.month, day.day).timestamp()
        end = start + 86400
        rng = random.Random(key)
        out, t, order = [], start, []
        ch = self.channel(cid) or {}
        while t < end:
            if not order:
                order = pool[:]
                if ch.get("recordings") or ch.get("feed"):
                    order.reverse()                         # recordings and feeds play in order (feeds newest first), on a loop
                else:
                    rng.shuffle(order)
            p = order.pop()
            out.append(dict(p, start=int(t), end=int(min(t + p["duration"], end))))   # last show is cut at midnight
            t += p["duration"]
        with self.lock:
            self._schedules[key] = out
            if len(self._schedules) > 60:
                self._schedules.pop(next(iter(self._schedules)))
        return out

    def live_programme(self, ch, t0, t1, title="", show=""):
        """One open-ended block for a live station, aligned to the half hour so guides draw it cleanly."""
        start = int(t0 - t0 % 1800)
        end = int(t1 - t1 % 1800 + 1800)
        return {"title": title or ch.get("tagline") or "Live", "show": show or ch["name"], "start": start, "end": end,
                "duration": end - start, "url": ch["streamUrl"], "item": "", "license": "live broadcast",
                "format": "mp3", "live": True}

    def programmes_between(self, cid, t0, t1):
        ch = self.channel(cid)
        if is_live(ch):
            return [self.live_programme(ch, t0, t1)]
        days = {datetime.fromtimestamp(t0).date(), datetime.fromtimestamp(t1).date(),
                (datetime.fromtimestamp(t0) - timedelta(days=1)).date()}
        progs = []
        for d in sorted(days):
            progs.extend(self.schedule(cid, datetime(d.year, d.month, d.day)))
        progs.sort(key=lambda p: p["start"])
        # a programme that started yesterday may overlap today's first slot: drop overlaps
        out = []
        for p in progs:
            if out and p["start"] < out[-1]["end"]:
                continue
            if p["end"] > t0 and p["start"] < t1:
                out.append(p)
        return out

    def now_next(self, cid, now=None):
        now = now or time.time()
        progs = self.programmes_between(cid, now - 1, now + 4 * 3600)
        cur = next((p for p in progs if p["start"] <= now < p["end"]), None)
        nxt = next((p for p in progs if p["start"] >= (cur["end"] if cur else now)), None)
        return cur, nxt

    def status(self, cid):
        if is_live(self.channel(cid)):
            return {"programs": 1, "fetched": 0, "building": False, "error": "", "live": True}
        pool = (self.pools.get(cid) or {})
        return {"programs": len(pool.get("programs") or []), "fetched": int(pool.get("fetched") or 0),
                "building": cid in self.building, "error": self.errors.get(cid, "")}
