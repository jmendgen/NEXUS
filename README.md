# NEXUS — Roku VOD channel + local CDN with dynamic ad insertion and agentic title recommendation.

```
roku/            BrightScript / SceneGraph channel source (1280x720 UI, plays 1080p)
cdn/             NEXUS CDN: Python 3 standard library only, nothing to install
  server.py      origin + catalog API + ad decisioning + Kick live resolver + admin
  kickchat.py    Kick chat via Kick's official API (signed webhooks on port 8789)
  admin/         web admin UI  ->  http://localhost:8787/admin
  data/db.json   live database (created from seed.json on first start)
  media/         videos/, ads/, images/   (served with HTTP Range support)
tools/           media_gen.swift (artwork, logo letters, demo 1080p videos/ads)
                 make_intro_sound.py (synthesised intro cue)
build.sh         builds dist/NEXUS.zip (simulator + Roku) or dist/NEXUS-Roku.zip (--roku, for the Roku player)
```

## Quick start

```bash
cd cdn && python3 server.py
```

```bash
./build.sh
```

1. Start the CDN with the first command and leave it running.
2. Build the package with the second command. It writes your Mac's LAN IP into `roku/config.json`, so the same zip works in the simulator and on a real Roku.
3. Open `dist/NEXUS.zip` in **BrightScript Simulator**: drag it onto the window, or use File → Open.
4. On a real Roku, build the player package and upload it: enable developer mode, open `http://<roku-ip>`, and upload `dist/NEXUS-Roku.zip`.

```bash
./build.sh --roku
```

`--roku` refuses `localhost` (a Roku can't reach it) and always uses the Mac's LAN address. Dolby audio stays on automatic detection: a Roku that can't decode AC3 itself (many only pass it through to the TV) gets the CDN's AAC copy, just like the simulator. Every build first copies the zip it replaces to `dist/backup/<name>-<date>.zip`. If you only use the simulator on this Mac, `./build.sh localhost` also works.

## The app

* **Intro (5 s):** dark blue screen. Each NEXUS letter spins on its vertical axis and locks into place in turn, with an echoed sci‑fi ping. When the title is complete you hear a trumpet chord, a cymbal crash and a timpani hit, followed by a light flash and a slow push‑in. Press OK to skip.
* **Layout:** side navigation on the left (1/5, 256 px) with Bauhaus icons (■ Home, ▲ Discover, ● Live) and content on the right (4/5).
* **Home:** a hero area showing metadata for the focused title, and rows for New Arrivals (always first: titles added in the last 14 days, or tagged `new`, newest first), Continue Watching (saved on the device), the agent's Recommended row, My List, the agent's "Just added" announcement, Popular, Movies, Popular Series and Featured Movies.
* **Discover:** five dropdowns: Type (Movie / Series), Genre, Decade (All decades, then the current decade first, back to the 1920s; it also narrows a director's or actor's filmography; `GET /api/catalog?decade=1990`), Director and Actor. Results appear in a poster grid; picking a director or an actor switches to that person's complete filmography (four Home-size posters per row) (see [Director and actor filmographies](#director-and-actor-filmographies)); titles you don't have can be handed off to Netflix, Prime Video, Disney+ and other channels on the Roku.
* **Trailer+:** rows of movie-trailer cards (For You, Want to see, New this week, a row per genre, Series, Documentary, Classics). OK opens a current trailer in the YouTube app or plays a public-domain classic; ✱ marks a trailer Want to see.
* **Nexus TV:** a programme guide (EPG) of ten computer & tech TV channels (1980s–2010s); OK watches live, UP / DOWN flips channels.
* **Radio:** a Braun-style receiver with 20 stations of 1980s and 1990s music and talk.
* **Live:** three Kick channels shown as cards (OK plays the selected channel), then a **YouTube Live** row: OK opens that stream in the official YouTube app.
* **Details:** backdrop, poster, year, runtime, rating, score, resolution, genres, description, director and cast. Play / Resume / From start buttons, plus an episode list for series.
* **Player:** pre-roll and mid-roll ad pods with an "AD 1 OF 2 · 0:08" countdown. Seeking is blocked during ads, and the title resumes exactly where it stopped.

## Dynamic ad insertion: how it works

**Decisioning happens on the server; stitching happens in the client.** This is the same model Roku's RAF uses for client‑side ads.

1. When playback starts, the app calls `GET /api/playback/<id>`.
2. The CDN reads the global ad rules and any per-title override, then picks ads from the pool for every break (round-robin, weighted or random). Each new playback can therefore get different ads. The response looks like this:
   `{ url, ads: { preroll:[{id,url,duration}], midrolls:[{offset:300, ads:[…]}] } }`
3. The app plays the pre-roll pod, then the title. When playback reaches a mid-roll offset, it stores the position, plays the pod, and resumes the title. If the viewer seeks past several breaks, only the last one plays.
4. The app reports impressions and completions to `POST /api/track`. The **Stats** tab in the admin UI shows them.
5. For standards-based players there are also `GET /vmap/<id>.xml` and `GET /vast/<adId>.xml`. For example, on a real Roku you can point RAF at the VMAP URL later.

**Setting up ads (admin → Ads / Ad Rules):** upload your 10-second MP4s (H.264/AAC, up to 1080p); the duration is detected automatically. Turn pre-roll and mid-roll on or off, set the mid-roll interval, the number of ads per break and the rotation strategy. On a single title (Titles tab → *Ad insertion*) you can choose global rules, custom offsets such as `45, 5:00, 12:30`, or no ads.

**Picture-in-picture ads (admin → Ad Rules → Ad format):**
* **Full-screen ad break**: the title pauses, the ad plays, and the title resumes (the default described above).
* **Picture-in-picture**: the title keeps playing full-screen with its sound. At each break the ad appears **silently** in the lower-right corner, in a gold frame with an "AD 0:08" countdown, and stays until its time runs out. The size is set as a percentage of the screen area (default 25%, which is 640×360). A pre-roll shows as a PIP ad about 4 seconds in, the ad freezes if you pause, and subtitles move above the window.
* **Both**: the pre-roll is a full-screen break (there is no title on screen yet to overlay), and the mid-rolls alternate: the first is picture-in-picture, the next full-screen, and so on. The schedule marks every break with its own `format`, and stats for nerds shows the format of the next break.
* Roku players and BrightScript Simulator have **one video decoder**, so a second video can't play on top. Instead, `tools/ad_sprites.swift` turns each ad into a **10 fps flip-book**: 320×180 frames with a light blur (so the enlarged window looks soft rather than blocky), 36 to a 1920×1080 JPEG sprite sheet (6×6, 3.6 seconds each), stored in `cdn/media/ads/sprites/<ad>/`. A Roku Premiere decodes about 1.5 megapixels of JPEG a second, so frame size and frame rate trade off: 24 fps at 256×144 still froze briefly on the TV, and 10 fps at 320×180 gives each sheet more than twice its decode time. The CDN makes the sheets automatically when it starts, whenever an ad is uploaded, and again whenever the frame size or frame rate in `server.py` (`SPRITE_W`, `SPRITE_FPS`, `SPRITE_BLUR`) changes.

**Why client-side and not server-side stitching (SSAI)?** True SSAI rewrites HLS playlists and inserts ad segments with `#EXT-X-DISCONTINUITY`. That requires every title and ad to be packaged as HLS, which needs ffmpeg (not installed on this Mac). The server's API is already split so SSAI can be added later: run `brew install ffmpeg`, package titles to HLS, and add a manifest‑stitching endpoint that uses the same `build_ad_schedule()` decisions.

## Smart ad rotation and skippable ads

Set **Rotation** to **smart** on the Rules tab, then open **Targeting** under each ad on the Ads tab. The picker ([cdn/adrank.py](cdn/adrank.py)) runs every time a schedule is built:

1. **Hard rules**: campaign dates; lowest audience rating (the stricter of the title's rating and the viewer's parental limit, so a kids profile never gets an alcohol ad); genres the ad must never appear next to; a daily cap per viewer; one ad per competitor group in each break.
2. **Score** = weight × (1 + genre fit + tone fit + pacing towards an impression goal − repetition today). A weighted random draw then picks the ads, so the best fits win most often but every allowed ad still gets airtime.

**Why this ad?** on the Ads tab shows, for any title and viewer, each ad's chance in the draw and why others are blocked (`GET /api/admin/ads/explain?title=&viewer=`).

**Skippable ads**: set *Skippable after* (seconds) for an ad. On the TV, a "Skip in 5" chip counts down and then OK skips the ad. This works for full-screen breaks and for picture-in-picture ads (the chip sits beside the PIP window). The app reports `impression`, quartiles, `complete` and `skip` (with the second it happened) to `/api/track`. VAST adds `skipoffset` and the same tracking events for RAF.

**Engagement** (Ads tab) = how much of the skippable part viewers watched: 0% means skipped the moment it was allowed, 100% means watched to the end. Phase 2 will feed this back into the score so ads that get skipped are shown less often.

## Device CPU and memory

While NEXUS runs, the app sends a heartbeat to the CDN every 5 s (`POST /api/device/heartbeat`: model, OS,
screen on show and its own memory view from `roAppMemoryMonitor`). For each active device the CDN
(`cdn/devperf.py`) then reads the Roku's developer ECP on port 8060: `/query/chanperf/dev` every second
(CPU % user/sys, memory used/anon/file/shared and the app limit) and `/query/r2d2-bitmaps` every 5 s
(graphics memory and the largest bitmaps). These only answer on a Roku in developer mode while NEXUS is the
app on screen; the BrightScript Simulator has no such endpoints and shows the app's own figures only.

* **Admin › Monitor › Device CPU & memory**: per TV, CPU, memory and graphics charts for the last 5 minutes
  with the limits, peaks, the current screen and the largest bitmaps. History is kept in memory (10 min).
* **Stats for nerds** on the TV: CPU, MEMORY and GRAPHICS rows (from `/api/stats/client`).
* `GET /api/admin/device-perf` returns the same data as JSON.

## IMDb ratings

**Titles → Update IMDb ratings** reads each title's rating from IMDb's official daily ratings file (`title.ratings.tsv.gz` from datasets.imdbws.com, for personal non-commercial use; IMDb has no free API and doesn't allow scraping). The file is kept in `cdn/data/imdb/` (git-ignored) and downloaded again when it is more than a day old.

Each title is matched to its IMDb id through the director filmographies NEXUS already caches from Wikidata, then a Wikidata search by title and year. If a match is wrong, set **IMDb id** on the title and update again. The rating is stored in `imdb` (shown as "8.1/10" on the TV and read by the recommendation agent), with `imdbVotes` and `imdbId`. Smart ad rotation doesn't use it.

## Why Python for the CDN

* It ships with macOS and needs **zero dependencies**, so `python3 server.py` is all you need. (The Node.js on this Mac is v9, which is too old for current tooling.)
* `ThreadingHTTPServer` with Range support handles a home network with several concurrent streams without trouble.
* All data lives in one JSON file (`cdn/data/db.json`), so it's easy to back up or edit by hand.
* For production scale, keep the same API and swap the media layer: put nginx or Caddy in front of `cdn/media`, or move to FastAPI.

## Content & metadata

**Uploads never overwrite each other.** If a file with the same name exists (case-insensitively, as on macOS), the new one is saved as `name-2.jpg`, `name-3.jpg` and so on.

* **Titles tab:** create or edit titles: type, year, runtime, rating, score, popularity, genres, collections (Popular / New / Featured), description, director, cast, poster (2:3), backdrop (16:9), and the video source. The source can be an uploaded file, a local path or a remote URL, as MP4 or HLS.
* **Series:** each episode card has an **Upload video** button, which detects the runtime automatically, plus **Mirror** for remote URLs. **Upload episodes…** lets you pick several video files at once. It adds one episode per file in file-name order and builds each title from the file name; for example, `S01E04 The Long Road.mp4` becomes *The Long Road*. Click **Save** when the uploads finish.
* **Mirror remote → local CDN:** downloads a remote video into `cdn/media/videos` so it's served locally.
* **Seed data:** 7 films and 2 series (7 episodes). All are original placeholder titles with 1080p demo videos generated locally by `tools/media_gen.swift`. There are also three 10-second demo ads. Several titles have custom mid-roll points; for example, *Nexus Signal* breaks at 0:45 and *Ochre Horizon* at 1:00 and 1:50. Replace them with your own videos in the admin UI.

## Trailer+ (movie trailers by genre)

**Trailer+** in the side menu (it replaced Retro TV) shows movie trailers as **rows of cards**, like a streaming home screen. The top of the screen shows the focused trailer (thumbnail, title, kind and year, length, genres) and what OK and ✱ do.

* **Rows:** For You (*because you watch X & Y*, or *Popular new trailers* for a new viewer), Want to see (when the viewer has marked any), New this week, one row per genre channel below, Coming to Series, Documentary, then Classics. Current-trailer rows are newest first, up to 24 cards each.
* **OK** on a current trailer opens a **hand-off card** like Discover's *Where to watch*: the CDN checks the Roku over ECP and sends `launch 837` with the video id (YouTube opens on the trailer and NEXUS closes; reopen it from Home). If YouTube isn't installed, OK on the card opens it in the Channel Store. In the **BrightScript simulator**, which can't run YouTube, the card plays a short animation instead (black, a red play mark, then a mock player with the trailer's thumbnail and a progress bar that runs for the trailer's length; OK pauses, Back returns). OK on a classic (marked PLAYS HERE) plays it inside NEXUS from the start, after one short ad, and then that classic channel carries on live (UP / DOWN switches between the two classic channels).
* **✱ (options)** toggles **Want to see** on a current trailer. Marking one counts its genres twice towards For You; the list is kept per viewer in `trailerWant` in `db.json`.
* **Thumbnails** are fetched once from KinoCheck (or the Internet Archive for classics), shrunk to 480 px wide and served by the CDN from `cdn/data/trailer_thumbs/` (git ignores it), as KinoCheck asks sites to host its images.

The channels below define the rows and still have a programme guide behind them (`/api/trailers/epg`, each slot as long as its trailer), which the agent picks and the admin use; the app no longer shows the guide.

| Ch | Channel | What's on |
|---|---|---|
| 01 | For You | new film trailers in the viewer's three most-watched genres (most-viewed new trailers until they've watched a few) |
| 02 | Premieres | every trailer released in the last 14 days |
| 03 | Action & Heroes | action, superhero, adventure |
| 04 | Thrills & Crime | thriller, crime, mystery |
| 05 | Fright Night | horror |
| 06 | Sci-Fi & Fantasy | science fiction, fantasy |
| 07 | Comedy | comedy |
| 08 | Drama & True Stories | drama, history, biography, war, romance |
| 09 | Family & Animation | animation, family |
| 10 | Documentary | documentaries, films and series |
| 11 | World Cinema & Arthouse | films not in English, and films from arthouse labels (tagged from Wikidata, see below) |
| 12 | Coming to Series | series trailers |
| 13 | Creature Feature | classic horror and sci-fi trailers, public domain |
| 14 | Golden Age | other classic trailers, public domain |

**Current trailers (channels 1–12)** come from [KinoCheck](https://api.kinocheck.com/)'s free API (no key needed for up to 1,000 requests a day; a fetch uses about 7): about 600 English trailers and teasers from the past year, plus popular documentaries from the past two years. KinoCheck's genres are German and are translated in `cdn/trailers.py`. The API has no trailer length, so each one is read once from the trailer's KinoCheck page and cached. **NEXUS never plays, downloads or relays these trailers.** On the TV, OK opens the trailer that's on now in the **YouTube app** (the CDN sends Roku ECP `launch 837`, the same hand-off as the Live section's YouTube row); Back in YouTube returns to the Roku home screen. These channels carry no ads.

**World Cinema & Arthouse:** KinoCheck has no genre for these, so after each fetch the CDN looks every film up once on **Wikidata** (CC0) by its IMDb id, 50 at a time, and caches the answer with the trailers (`_wd` in `trailers_cache.json`; films Wikidata doesn't know yet are tried again after a week). A film whose original language isn't English gets the genre **World Cinema**. A film distributed or produced by an arthouse label (A24, Neon, Mubi, Sony Pictures Classics, IFC, Janus, Kino Lorber, Curzon, Film4, BFI and others in `ART_LABELS` in `cdn/trailers.py`), or listed as an art or experimental film, gets **Arthouse**. Searchlight and Focus Features are left out because they also release mainstream genre films. Both tags count towards For You like any other genre.

**Synopsis:** the same Wikidata lookup finds each film's English Wikipedia article, and the first sentences of its intro (about two lines, ending at a full sentence where possible) show under the genres on the Trailer+ screen. Films with no article yet show none and the buttons stay in their usual place. The synopses are Wikipedia text under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/); the TV screen doesn't show a credit, so it's given here and in the admin's Trailer+ tab.

**Classic trailers (channels 13–14)** come from the Internet Archive's `movie_trailers` collection: only items with a public-domain or commercial-use Creative Commons licence **and** a date of 1977 or earlier (US films before 1978 lost copyright without a notice, which most trailers never had; uploaders set the licence tag, so a "public domain" trailer for a 1980s film isn't trusted). That leaves about 130 trailers. They play inside NEXUS like Retro TV did, joined in progress, with **one ad of 30 seconds or less** before and between trailers.

**For You:** opening a current trailer, or watching at least half of a classic one, adds one to each of its genres for that viewer (`trailerStats` in `db.json`). The top three genres make the channel; it updates when they change.

**Updating:** nothing refreshes on its own. **Admin → Trailer+ → Fetch trailers** replaces the whole list (current and classic) and shows how many trailers there are, when they were fetched and each viewer's genre counts. The channels' genres, kinds (`movie`, `show`) and day limits can be edited there. The recommendation agent can mark one trailer per channel with `publish_retro_picks(guide="trailers")`.

**Endpoints:** `GET /api/trailers/rows?viewer=` (the rows screen), `GET /trl/thumb/<key>.jpg` (mirrored thumbnails), `POST /api/trailers/want` (`{viewer, key, want}`), `GET /api/trailers/epg?hours=0.42&align=300&viewer=` (guide), `GET /api/trailers/tune/<id>[?item=<archive id>]` (classic channels only; `item` plays that trailer from the start first), `POST /api/trailers/open` (`{viewer, key, ip}` from the rows, or a guide slot; counts the genres and opens YouTube), `POST /api/trailers/watched`, `GET/PUT /api/admin/trailers`, `POST /api/admin/trailers/refresh`. The list is cached in `cdn/data/trailers_cache.json`, which git ignores.

## Retro TV (FAST channels, no longer in the app)

Trailer+ took Retro TV's place in the side menu and the admin. The engine, its channel settings and `/api/fast` are still on the CDN but its line-ups no longer refresh. The rest of this section describes how it worked.


**Retro TV** in the side menu offers 10 free, ad-supported "live" channels with a programme guide:

| Ch | Channel | Ch | Channel |
|---|---|---|---|
| 01 | Saturday Morning | 06 | Comedy Classics |
| 02 | Mystery & Detective | 07 | Hollywood Romance |
| 03 | Adventure Serials | 08 | Space Age |
| 04 | Creature Features | 09 | Retro Commercials |
| 05 | Twilight Anthology | 10 | Game & Variety |

This line-up was drawn at random from a library of public-domain themes; a fresh install starts from the defaults in `cdn/fast.py`. Some archive uploads carry a wrong public-domain tag, so the line-up has an **exclude** list and Saturday Morning's search terms leave out a few copyrighted shows.

**Content:** only **public-domain or Creative Commons** video from the **Internet Archive**. The licence filter runs on the search and is checked again on every item. NonCommercial (`-nc`) licences are excluded, because the channels carry ads. The uploader sets the licence tag, so spot-check the channels you keep before any commercial use.

**How it works (`cdn/fast.py`):**
* Each channel searches its archive collections with its own search terms and keeps a pool of playable MP4 episodes and films. The pool is cached for a week in `cdn/data/fast_cache.json`.
* A **24-hour line-up** is built per channel for each local day. It's random but stable for that day, and the last show is cut at midnight. In testing, all 250 scheduled programmes decoded in Chromium.
* `GET /api/fast` gives each channel's Now/Next, `GET /api/fast/epg?hours=2.5` gives the guide grid, and `GET /api/fast/tune/<id>` gives the current programme plus how far into it the broadcast is.

**In the app:**
* The **guide** shows channels down the side and two and a half hours across, with a "now" line, plus a Now/Next panel with a progress bar. Up/Down chooses a channel and OK tunes in.
* **Tuning in** shows TV static and the channel number, then your pre-roll ad, then the programme **joined in progress**. The time spent on ads is counted, so you stay "live".
* **During playback:** Up/Down flips channels, OK shows the channel banner (Now/Next), and Back returns to the guide. Seeking is off, as on broadcast TV.
* When a programme ends, a **mid-roll ad break** plays, then whatever is on next.

**Admin → Retro TV** (removed with Trailer+): rename, renumber, recolour or disable channels; change the archive collections, search terms and minimum/maximum programme length; **pin** or **exclude** specific archive items by identifier; and **rebuild** a line-up.

## Nexus TV (computers & tech, 1980s–2010s)

A second guide in the same style as Retro TV (red heart in the menu), with ten channels from the
Internet Archive collection [Computers & Technology Videos](https://archive.org/details/computersandtechvideos):

| # | Channel | Years | From |
|---|---|---|---|
| 1 | Chronicles '80s | 1983–1989 | *Computer Chronicles* (episodes dated in the 1980s) |
| 2 | Chronicles '90s | 1990–2002 | *Computer Chronicles* |
| 3 | Net Cafe | 1996–2002 | *Net Cafe*, the early web |
| 4 | Bulletin Board | 1980s computing | *BBS: The Documentary* interviews + KansasFest (Apple II) talks |
| 5 | DL.TV | 2005–2009 | *DL.TV* |
| 6 | Cranky Geeks | 2006–2010 | *Cranky Geeks* |
| 7 | Diggnation | 2005–2012 | *Diggnation* |
| 8 | Hak5 | 2005–2013 | *Hak5* |
| 9 | Ben Heck Show | 2010–2014 | *The Ben Heck Show* |
| 10 | Tech News Today | 2010–2016 | *Tech News Today* |

* **Licences:** Nexus TV streams straight from archive.org (nothing is downloaded or re-hosted).
  Channels 4–10 only take items with a Creative Commons licence; most are BY-NC-SA, which is fine
  without ads. **Ads** run only around programmes whose own licence allows commercial use (public domain,
  or CC without NC), with the same smart ad rules as Retro TV; NC and collection-licensed programmes stay
  ad-free (today that leaves the BBS Documentary episodes). The admin's **Nexus TV** tab edits the
  channels, shows how many programmes per channel may carry ads and rebuilds line-ups; the **Radio** tab
  does the same for the radio stations (no ads). *Computer Chronicles* and *Net Cafe* come from the collection the Internet Archive
  runs with the shows' producer. Uploads of broadcast series without a licence (BBC micro programmes,
  *Bad Influence!*, G4) are left out. Retro TV keeps its stricter rule (public domain or commercial-use
  CC only), because it carries ads.
* **Guide:** each channel picks 50–70 episodes (weekly reshuffle, most-watched first), 19–44 hours per
  channel. The guide shows the episode name and "Series · year", e.g. *Battle of the Browsers ·
  Computer Chronicles · 1997*. Arabic-subtitled duplicates of *Computer Chronicles* are skipped.
* The line-up lives in `NEXUS_CHANNELS` in `cdn/fast.py` (copied into `db.json` → `nexustv` on first
  run). Channel fields: `collections`, `years`, `licence` (`cc` or `collection`), `series`,
  `excludePrefix` (skip identifiers starting with it), `minLength` / `maxLength`, `items`, `perShow`. It uses the same engine as Retro TV:
  `/api/nexustv/epg`, `/api/nexustv/tune/<id>` and `/api/admin/nexustv`.
* The Roku side reuses `RetroView` with different `api`, `section`, `subtitle` and `accent` fields
  (see `MainScene.xml`).

## Radio (1980s & 1990s)

Twenty stations built from 1980s and 1990s broadcasts in the Internet Archive collection
[Old Time Radio](https://archive.org/details/oldtimeradio). Nine music stations sit on the FM dial
(Charlie Tuna, Wolfman Jack, WFUV, KTEQ college radio, smooth-jazz airchecks, country, concert hall,
nostalgia DJs) and eleven talk stations on AM (WNBC mornings, Art Bell, Paul Harvey, Mutual Radio
Theater, interviews, news & speeches, Bradbury, comedy, mystery, sci-fi and sports).

* **Design:** a receiver inspired by 1970s Braun design: off-white body, perforated grille, a black
  glass LED display with 7-segment channel, frequency and clock digits, a two-band tuning scale with
  an orange needle, and 20 round preset keys. The signal meter moves while audio plays.
* **Remote:** LEFT / RIGHT tunes, UP / DOWN switches key row, OK turns the radio on or off,
  FF / REW step through all stations. While the radio is on, it retunes 0.6 s after you stop on a station.
* **Broadcast-style:** like Retro TV, each station has a daily line-up. Tuning in joins the programme
  that is on air at the right point (`/api/radio/epg`, `/api/radio/tune/<id>`). Audio streams from
  archive.org through the CDN relay `/api/radio/stream`, which only serves files from the line-ups.
* The stations are `RADIO_CHANNELS` in `cdn/fast.py`. Each groups series by title, limited to
  1980–1999. These are broadcast recordings, many without a licence statement, so Radio never inserts ads.
* The artwork (`led-*.png`, `radio-*.png`, `icon-radio.png`) is drawn by `tools/media_gen.swift`
  (`brand` mode). Its tuning-scale geometry must match `needleX` in `RadioView.brs`.

### Live stations (personal use)

Live broadcasts have their own list, `db.json` → `radioLive.stations`, managed on the admin's Radio tab
(**Live radio stations**), apart from the Internet Archive stations in `radio.channels`. They take the first
preset keys, in their list order, and the archive stations follow. Each needs a `streamUrl` (MP3/AAC
Icecast or HLS). An optional `nowPlayingUrl` points to JSON with `nowPlaying.record.title/composer` or plain
`title/artist`. Set it to `icy` to read the `StreamTitle='Artist - Title'` metadata that many Icecast streams carry.
The display refreshes it about every 20 s. A live station has no line-up and nothing is
recorded.

* **Real Roku:** plays the broadcaster's stream URL directly. The CDN doesn't relay it.
* **BrightScript Simulator:** its audio player downloads a whole file before playing, so an endless
  stream stays silent. When the CDN sees the simulator (by ECP, like the hand-off), `cdn/radiolive.py`
  reads the station while the simulator listens. It serves the stream in finished MP3 pieces
  (`/api/radio/live/<id>/piece.mp3`), aligned to frame headers, about 12 s behind live. The receiver
  plays them back to back with a short gap between pieces. Nothing is written to disk, and the reader
  stops a minute after the simulator stops asking.

Most broadcasters only license their stream for their own website and apps. Keep such stations in
`db.json`, which is git-ignored, for your own listening: never add them to `RADIO_CHANNELS`, the seed or
the public repo. With more than 20 stations in all, the receiver fits 11 preset keys per row.

## MKV files

Upload `.mkv` films, episodes or ads exactly like MP4s; the file pickers accept MKV. The app plays them with `streamFormat: "mkv"`, which Roku supports natively. The CDN serves them as `video/x-matroska` with Range requests, so seeking works.

**When you upload an MKV**, `cdn/mkv.py` (pure Python, no ffmpeg) reads the file and:
* fills in the **duration** and **resolution**;
* **extracts embedded text subtitles** (SRT, ASS/SSA or WebVTT tracks) into `cdn/media/subtitles/` and adds them as subtitle tracks, labelled by language;
* shows a **compatibility check**:

| | Roku | BrightScript Simulator |
|---|---|---|
| Video | H.264, HEVC, VP9, AV1 (newer models) | H.264, VP8, VP9, AV1 |
| Audio | AAC, AC3, E‑AC3, MP3, FLAC, Opus | AAC, MP3, Opus, Vorbis, FLAC |
| Subtitles | text tracks (extracted automatically) | same |

For example, Xvid/DivX video, DTS-only audio, or image-based PGS/VobSub subtitles are flagged with an explanation. For an MKV you copy into `cdn/media/videos/` yourself, type its path and click **Inspect MKV**.

**Demo:** *Neon Rain* is an H.264/AAC MKV with an embedded English subtitle track. `tools/mp4_to_mkv.py` can turn any H.264/AAC MP4 into an MKV without re-encoding and can embed SRT files: `python3 tools/mp4_to_mkv.py in.mp4 out.mkv --srt subs.srt:eng:English`.

## Adaptive streaming (HLS ladder)

A single MP4 has one bit rate, so it stalls when the Wi-Fi drops below it. The CDN therefore turns every local video into an **adaptive HLS ladder** in the background:

| Level | Resolution (16:9) | Video | Audio |
|---|---|---|---|
| 1080p | 1920×1080 | H.264 High, ~5 Mb/s | shared AAC stereo 128 kb/s |
| 720p | 1280×720 | H.264 High, ~2.8 Mb/s | shared AAC stereo 128 kb/s |
| 480p | 854×480 | H.264 Main, ~1.4 Mb/s | shared AAC stereo 128 kb/s |
| 360p | 640×360 | H.264 Main, ~0.75 Mb/s | shared AAC stereo 128 kb/s |

* **Output:** `cdn/media/hls/<name>-<hash>-v<version>/master.m3u8`, plus one folder per level (`index.m3u8`, `init.mp4`, 6-second fMP4 segments) and an `audio/` folder. The levels are video only; the sound is one AAC rendition (`#EXT-X-MEDIA TYPE=AUDIO`) that every level shares. Roku plays no sound from fMP4 segments that mix audio and video. The ladder version is part of the folder name, so a layout change gets new URLs and players never mix in cached segments of the old one. Every level uses the same 2-second keyframe pattern, so the player can switch at any segment. Levels above the source resolution are skipped, and narrower pictures (e.g. 4:3) get proportionally lower bit rates.
* **Encoder:** `tools/hls_ladder.swift` (AVFoundation + VideoToolbox, hardware H.264, nothing to install), compiled on first use. MP4/MOV are read by AVFoundation. For MKV, `cdn/mkv.py` indexes the video packets and VideoToolbox decodes them; the audio track (AAC, MP3, or Dolby turned into AAC by `dolby2aac`) goes in alongside.
* **When:** each video upload is queued right away. At CDN start, every catalogue video without a current ladder is queued, shortest first. Pressing play on a title moves it to the front of the queue. A trailer takes about 15 seconds; a 45-minute episode a few minutes. A ladder is rebuilt automatically if the source file changes.
* **Playback:** `/api/playback` returns `master.m3u8` (`streamFormat: "hls"`) once the ladder exists, and the original file until then. Roku plays it with `SwitchingStrategy: full-adaptation` and measures throughput to choose a level; the BrightScript simulator (hls.js) does the same. Every level is H.264 + AAC, so HEVC and Dolby-audio titles also play in the simulator without the separate compat copy. Stats for nerds (**UP** in the player) shows an **ADAPTIVE** row with the levels, and the current one in brackets on a Roku.
* **Admin:** `GET /api/admin/hls` lists every catalogue video with its state (queued / running with progress / done with levels / error). Setting `adaptiveStreaming: false` (`PUT /api/admin/settings`) goes back to single files; `?hls=0` on `/api/playback` does it for one request.
* **Testing slow Wi-Fi:** use the [Network lab](#network-lab-bandwidth-limit) on the Monitor tab.
* **Disk space:** a ladder takes roughly 1.3× the size of a 5 Mb/s 1080p file (about 4.5 GB per hour of video).

## Network lab (bandwidth limit)

A test tool for adaptive streaming: limit how fast the CDN sends to one TV and watch where the player changes level. It's at the top of the admin **Monitor** tab (`cdn/shaper.py`).

* **The limit:** a token bucket per TV (by IP address), shared by all of that TV's connections. A Roku fetches audio and video segments in parallel, and a per-connection limit would let it through at twice the rate. While a limit is on, media goes out in 16 KB pieces, so data arrives evenly like slow Wi-Fi instead of in bursts. It covers everything the CDN sends that TV (HLS video and audio, single files, ads); artwork and the API are never limited. Tested: a 4 Mb/s limit delivered 4.07 Mb/s, and two parallel downloads shared it.
* **Slider:** 0.3–50 Mb/s on a logarithmic scale, so the low range where levels change gets most of the travel. Gold ticks mark each level's bandwidth from the master playlist of the title that TV is playing. Choose **All TVs** or one TV; **Off** removes the limit. **Presets:** good 5 GHz (30 Mb/s), average (12), weak 2.4 GHz (6), far room (3), very poor (1.2).
* **Extra latency:** 0–300 ms before each media response, like a distant or congested network.
* **Staircase test:** steps the limit down by a percentage every N seconds to a floor, then optionally back up, and logs every switch on the way.
* **Level switches:** every change of level with the limit in force at the time, how long after the last limit change it happened, the Wi-Fi speed of recent segments, the seconds buffered and the stall count. *Fetching* is the player's decision: the CDN sees it start downloading another level, so this works with every player, including the simulator. *Playing* follows when that level reaches the screen (Roku telemetry). The dashed line on each TV's Wi-Fi chart shows the limit.
* **Reading the results:** with HLS over TCP, a slow network never causes macroblocking. The player steps down, or stalls when its buffer runs dry. If a level shows blocky pictures, that level's encoding needs more bits (`tools/hls_ladder.swift`). Expect the player to step down below a level's listed bandwidth and only once its buffer starts to drain, often 10–30 s after the limit drops. It steps up more cautiously. A trailer may be fully buffered before the limit bites, so use a full episode for down-switch tests.
* **API:** `GET/PUT /api/admin/shaper` (`enabled`, `target`, `kbps`, `latencyMs`), `POST /api/admin/shaper/ramp` (`fromKbps`, `toKbps`, `stepPct`, `stepSec`, `upAgain`, `target`, or `stop`). The switch log is part of `GET /api/admin/live-stats` (`lab`).

## Streaming statistics

**On the TV: "Stats for nerds".** During playback, press **UP** to show or hide it (in Retro TV, where Up/Down flip channels, use **✱**). It updates every second:

| Row | Shows |
|---|---|
| Resolution / Codecs / Format | e.g. `1920×1080 · 23.98 fps`, `H.264 · AAC 2ch`, `MKV · Matroska (progressive)` |
| Bitrate | Rendition bitrate (device) or the file's average bitrate (CDN) |
| Throughput | Measured bitrate (device), or what the CDN is sending *to this device* right now, plus MB delivered |
| Adaptive | The HLS levels on the CDN, with the one playing in [brackets] (device) |
| Buffer | Seconds downloaded ahead of the playhead, plus rebuffer count and total stall time. On a Roku, HLS buffer comes from each downloaded segment *(network, device)*. Single MP4/MKV files report no level on Roku, so the CDN works it out from how far into the file it has sent *(CDN estimate)*; the simulator gets the same estimate for HLS. While the player is refilling after a stall it shows `refilling 43%`. |
| Startup | Time to first frame |
| Source | Local CDN · simulator AAC copy · live relay · Internet Archive · Kick, plus the API round-trip time |
| Playback / Ads / Subtitles | Position and state · ad format, next break, ads served · subtitle track and cue count |

Plus a throughput **sparkline** for the last 60 seconds. Values tagged *(device)* come from the Roku Video node, and a real Roku fills all of them. Values tagged *(CDN)* are measured by the CDN or read from the media file, so they also work in BrightScript Simulator, which leaves most device fields empty. Anything unavailable shows as `n/a`; nothing is invented.

**In the admin page: Monitor tab.** Live (1 s) panels for current CDN throughput, active streams, devices, data served and ad impressions in the last minute. A **throughput chart** covers the last 3 minutes and an **ad impressions per minute** chart the last 30 minutes. Tables list **active streams** (device, title, type, rate, data sent, duration) and **bytes served per title**. `cdn/meter.py` counts every byte sent for video, audio, ads and the live relays, and the data feeds `GET /api/admin/live-stats` and `GET /api/stats/client`.

**Wi-Fi playback · per TV** (also on the Monitor tab, `cdn/netmon.py`). While the player is open, every NEXUS TV reports to `POST /api/telemetry` every 5 seconds, and the CDN adds its own measurements. Each TV gets a card with:

| Panel | Source |
|---|---|
| **Wi-Fi**: network name, band (2.4 / 5 GHz), 802.11 protocol, signal (dBm) and quality, link rate, 5 GHz support | the TV (`roDeviceInfo.GetConnectionInfo`, every 30 s) + Roku ECP `/query/device-info` |
| **Ping to TV**: average, max, jitter, packet loss over the last minute | the CDN pings the TV every 5 s |
| **Wi-Fi speed (segments)**: median and slowest speed of the last HLS segment downloads, and download time as a fraction of playing time (×RT; above 1 the Wi-Fi can't keep up with that level) | each segment's size and download time, from the Roku player |
| **TV measured** / **CDN sending** | the Roku's own throughput estimate / bytes the CDN is sending that TV |
| **Level playing**, level switches; **Buffer ahead**; **Stalls**, stall time, start-up time | the player |

Below that: a 10-minute chart (TV-measured throughput, level bit rate, seconds buffered), the last segment downloads, a timeline of level switches, stalls, starts and stops, and plain-language warnings. Examples: the TV is on 2.4 GHz although it supports 5 GHz; the Wi-Fi has little headroom over the level playing; pings are being lost; a title is still a single file. All of this is kept in memory for the last 10 minutes per TV. The BrightScript simulator reports too, but it fills fewer fields (no per-segment data).

## Agentic recommendations (MCP)

The CDN has an **MCP server** at `http://localhost:8787/mcp` (Streamable HTTP, JSON responses, standard library only). It doesn't run an AI itself: you connect an MCP client, ask it to refresh recommendations, and it publishes a **Recommended for you** row that the app shows on Home (badged **AI**, with the agent's reason under the banner title).

**Connect a client**

- Claude Code: `claude mcp add --transport http nexus http://localhost:8787/mcp`
- Claude Desktop (local servers only): add to `claude_desktop_config.json`
  `"nexus": { "command": "python3", "args": ["<project>/cdn/mcp_stdio.py", "http://localhost:8787/mcp"] }`

Then ask *"Refresh the NEXUS recommendations"*, or use the server's `refresh_recommendations` or `daily_refresh` prompt.

**Connecting from the admin page** (Agents tab → Recommendation agent, `cdn/agent_connect.py`):

* **Agent connections On / Off:** while off, the CDN refuses every MCP client with "NEXUS agent connections are switched off", so nothing can read viewers or publish rows. The setting is saved (`settings.mcpEnabled`).
* **Claude Desktop → Connect / Update / Remove:** writes the `nexus` entry in `~/Library/Application Support/Claude/claude_desktop_config.json` (the stdio bridge pointed at `http://localhost:8787/mcp`) and keeps the previous file as `claude_desktop_config.json.nexus-backup`. Quit Claude Desktop (⌘Q) and reopen it afterwards.
* **Claude Code → Connect / Remove:** runs `claude mcp add --scope user --transport http nexus http://localhost:8787/mcp` (or `mcp remove`), so every new Claude Code session has the NEXUS tools. The `claude` command is taken from PATH or from the Claude desktop app. The status also shows a setting that only this project has.
* **Test connection:** does the MCP handshake the way a client does and reports the tool count.
* **Refresh recommendations now / Run daily refresh:** runs Claude Code headless on this Mac with the server's `refresh_recommendations` or `daily_refresh` prompt (`cdn/agent_run.py`). The run is locked down: no built-in tools (`--tools ""`), only this CDN's MCP server (`--mcp-config … --strict-mcp-config`), and only its tools allowed (`--allowedTools mcp__nexus`). So it can read viewers, the catalogue and the guides and publish rows, picks and the announcement, nothing else. It uses the Claude account signed in to Claude Code on this Mac; the first time, run `claude` in Terminal, type `/login` and sign in (the page shows the exact command). One run at a time; the result, duration and cost show under the buttons.
* These buttons change apps on the Mac, so the CDN accepts them only from the Mac itself (`http://localhost:8787/admin`), never from another device on the network.
* The stdio bridge retries for 30 s while the CDN is unreachable, so a CDN restart doesn't make Claude Desktop drop the NEXUS tools.

**Tools:**
* **Per viewer:** `list_viewers`, `get_viewer_profile` (history, finished / in progress / abandoned, thumbs up/down, My List, parental limit, genre and director affinity), `search_catalog` (with `exclude_finished_by` it also drops thumbs-down titles and titles above the viewer's limit), `get_title`, `get_trending`, `publish_recommendations` (validates every id and refuses titles above the viewer's limit), `clear_recommendations`.
* **Home announcement:** `list_new_titles` (added in the last N days, and whether each is already announced), `publish_announcement` (a "New on NEXUS" row on every viewer's Home with a blurb per title, shown for 7 days by default, banner kicker JUST ADDED), `clear_announcement`.
* **Retro TV and Nexus TV picks:** `get_retro_guide` (upcoming programmes per channel), `publish_retro_picks` (one programme per channel, matched by its start time). They take `guide`: `trailers` (Trailer+), `nexustv`, or `retro` (default; Retro TV is no longer in the app). Each guide keeps its own picks, so publishing one doesn't replace the other. Picks show as ✦ in the guide and with the reason in the info panel, and expire when the programme ends. The `daily_refresh` prompt covers Trailer+ and Nexus TV. MCP clients load the tool list when they connect, so reconnect (or restart Claude Desktop) to see the `guide` option.

**Daily refresh:** the CDN never runs an AI, so the schedule lives in the client. A Claude scheduled task, **NEXUS daily recommendations refresh** (`~/.claude/scheduled-tasks/nexus-daily-refresh/`), runs every morning at about 06:00: it refreshes every viewer's row, announces anything new from the past week and sets Trailer+ picks (the task predates Nexus TV; add a `guide="nexustv"` step to it, or run the `daily_refresh` prompt, which covers both). It runs while the Claude app is open (or on its next launch) and needs the CDN running. Edit or run it from **Scheduled** in the Claude sidebar.

**Where the data comes from:** each Roku gets a viewer id on first launch (stored in its registry). While a film or episode plays, the app reports progress to `POST /api/watch` every 30 s, on BACK and when it finishes; history is kept in `cdn/data/viewers.json`. Home re-checks every 20 s, so a newly published row appears without restarting the app.

**Admin → Agents** shows the endpoint, connected clients, each viewer's history, My List, thumbs and parental status (with a **Reset PIN & limit** button), the published rows (with a Clear button), the current announcement and Trailer+ picks, and a live log of the agent's tool calls.

## My List, ratings and parental controls

Everything here is stored per TV (viewer id) on the CDN, in `cdn/data/viewers.json`.

* **My List and thumbs:** on a title's page, press DOWN for **MY LIST**, **LIKE** and **DISLIKE** (press again to undo). My List appears as a row on Home. Thumbs feed the agent: likes count as a strong taste signal, and disliked titles are never recommended.
* **Parental controls:** **Settings** in the side menu. Choose a rating limit (OFF, G, PG, PG-13 or PG-16; PG-18 is the top rating, so OFF covers it). Titles above the limit disappear from Home, Discover, My List, the announcement and the agent's picks, and `/api/titles` and `/api/playback` refuse them for that TV.
* **PIN:** the first time you set a limit you choose a 4-digit PIN (UP/DOWN change a digit, LEFT/RIGHT move, OK enters). After that the PIN is needed to change the limit. The CDN keeps only a salted PBKDF2 hash, and five wrong PINs lock entry for five minutes. Forgot it? Use **Reset PIN & limit** in Admin → Agents.
* Limits apply per TV, not per person: NEXUS has no user profiles yet.

Security: the endpoint rejects browser requests from non-local origins (DNS-rebinding guard), but like the admin page it is reachable from your LAN, so only run the CDN on a network you trust.

## Music (NEXUS Amp)

**Music** holds two live recordings from the Internet Archive:
* **Grateful Dead**, Campus Stadium, UC Santa Barbara, 4 June 1978 (soundboard, 20 tracks), from the [Grateful Dead collection](https://archive.org/details/GratefulDead).
* **Jazz Alliance**, Jonesboro Public Library, Arkansas, 27 September 2011 (16 tracks): [ja2011-09-27](https://archive.org/details/ja2011-09-27).

The line-up is `SHOWS` in `cdn/music.py`. Track titles come from the file metadata, or from the file name when there is none.

**Look:** the section is skinned like a late-90s desktop media player. It is NEXUS's own design and uses no third-party skin or logo.
* **Library page:** a "Media Library" window with a scrolling green LCD banner and an idle analyzer. Each show has its artwork, venue, date, track count and source.
* **Player:**
  * **Main window:** a green 7-segment clock that blinks when paused, a scrolling title marquee, kbps / kHz / stereo readouts, a 24-band analyzer with falling peak caps, a seek bar and bevelled transport buttons that light up with the play state.
  * **Equalizer:** sliders that drift with the music, plus a response-curve readout.
  * **Visualizer:** a rainbow oscilloscope with fading trails, or a mirrored spectrum. **✱** switches between them.
  * **Playlist editor:** the show artwork and a green-on-black track list.
* **Remote:** **OK** plays or pauses, or plays the highlighted track. **Left/Right** skips tracks, **Up/Down** browses the playlist, **FF/RW** jumps 30 seconds, **✱** changes the visualizer and **Back** returns to the library.
* **Spectrum:** Roku's Audio node doesn't give apps the audio samples, so the **CDN analyses each track when it starts**. It decodes the track with macOS `afconvert` and runs an FFT into 24 bands at 10 fps. All the animations follow those bands. They are simulated until the analysis is ready, and only the band data is kept, in `cdn/data/spectrum/`.
* **Audio:** streamed through a CDN relay with seeking support (`/api/music/stream/<track>.mp3?u=…`), restricted to the listed shows' tracks.
* **Skin artwork:** `amp-*.png` is drawn by `tools/media_gen.swift` (`brand` mode). The window chrome is built in `roku/components/AmpSkin.brs`.

**Licence note:** the recordings are streamed for **non-commercial** listening only. The Grateful Dead allow free streaming, and soundboards are stream-only. So the Music section carries **no ads**, and the audio is never stored.

## Dolby Digital (AC3 / E‑AC3) audio

Real Roku devices play Dolby Digital natively: they decode it, or pass it to a soundbar or AV receiver. **BrightScript Simulator plays video through Chromium, which has no Dolby decoder**, so AC3-only titles would be silent there.

**What NEXUS does (`cdn/compat.py`, no ffmpeg needed):**
* When a film or episode with **Dolby-only audio** is uploaded (MKV or MP4), the CDN makes a **simulator copy** in the background, `<name>.sim.mkv`. The video is copied untouched, and the Dolby track is decoded by macOS (AudioToolbox via `afconvert`) and re-encoded as **stereo AAC**, with 5.1 downmixed. The writer streams, so multi-GB films convert with little memory.
* **Track choice:** on files with several Dolby tracks, the CDN converts the one named "Original", then your preferred language (setting `audioLanguage`, default `eng`), then the default track. Example: *Fargo* has four Russian dubs plus the original English 5.1, and the English one is used.
* **The app decides per device:** at start-up it asks `roDeviceInfo.CanDecodeAudio({Codec:"ac3"})`. A Roku answers yes and keeps the original surround file. The simulator answers no, so the app requests the AAC copy (`/api/playback/<id>?compat=1`). To force a mode, set `"compatAudio": "always"` or `"never"` in `roku/config.json`.
* **Decoder:** macOS has an E‑AC3 decoder but no plain AC3 decoder, so `tools/dolby2aac.swift` parses the Dolby frames itself and feeds them to the E‑AC3 decoder (which also decodes AC3). It then downmixes 5.1 to stereo using the ITU coefficients and a soft limiter. It's compiled automatically on first use; Xcode Command Line Tools are required. A 51-minute *Fargo* episode converts in about 2½ minutes.
* **Admin:** uploads show "🔊 converting… / ✓ simulator copy ready". **Media → Make simulator copies for Dolby (AC3) titles** checks the whole catalogue and converts anything that still needs it. The original files are never changed.

## Subtitles (SRT)

**Adding subtitles (admin → Titles):**
* **Films:** in *Subtitles (.srt)*, click **+ Subtitle track**, enter a label (for example `English`) and a language code (`en`), then use **Upload .srt**. You can add as many tracks as you like.
* **Series:** each episode row has its own **SRT** upload.
* Click **Save** afterwards.

Uploads are checked and converted to UTF‑8, so files saved as UTF‑8 with a BOM, UTF‑16 or Windows‑1252 all work. A file with no valid cues is rejected with an error. WebVTT timestamps are also accepted, and styling tags such as `<i>` or `{\an8}` are stripped. You can also copy files into `cdn/media/subtitles/` and type the path.

**In the app:**
* The title page shows **SUBTITLES ON / OFF** whenever a film or any of its episodes has subtitles. Episodes with subtitles are marked **CC**.
* During playback, the **✱ (options)** key on the Roku remote cycles *Off → track 1 → track 2 → Off* and shows a small "CC: English" notice.
* Your on/off choice and preferred language are saved on the device and used for every title.

**How it works:** `GET /api/playback/<id>` lists the tracks, and `GET /api/subtitles?path=…` returns the parsed cues as JSON. The player draws each cue itself, timed to the video position, with a drop shadow on a translucent box, and hides subtitles during ad breaks. This works the same in BrightScript Simulator, which can't load sideloaded SRT files, and on real Roku devices.

The demo subtitles are on *Nexus Signal* (English and Español) and all four *Signal & Noise* episodes.

## Livestreams (Kick)

Each channel in the **Live** tab has two settings:

* `source=kick`: the CDN calls `kick.com/api/v2/channels/<slug>` and gets the channel's live status and HLS `playback_url`.
* `delivery=direct`: the Roku plays Kick's HLS URL directly.
* `delivery=proxy`: the CDN relays the playlist and segments through `/live/<id>/index.m3u8`. Use this if the player can't reach Kick's CDN or hits CORS errors in the simulator.
* `source=hls`: plays any HLS URL, for example your own OBS/ffmpeg output.

**Use `proxy` in BrightScript Simulator.** Kick's HLS URLs carry a token that only allows kick.com web origins. The simulator plays HLS like a web browser, so `direct` fails there with a CORS error; a real Roku isn't affected. In the slug field you can enter `wappyflanker` or paste the full `https://kick.com/wappyflanker` URL.

If a channel is offline, or Cloudflare blocks the lookup, the **fallback HLS** (Apple's public test stream) plays and the card shows **TEST**. Leave the fallback field empty to turn this off. Defaults are xqc, adinross and amouranth; change them in the admin UI.

**Live previews.** Each Kick card has a 16:9 preview window on its right edge. The focused card plays a muted live preview of the stream, which starts 0.7 s after focus settles so scrolling doesn't open a stream per card. A tag in the corner says LIVE, or TEST for the fallback stream. Roku decodes one video at a time, so the other cards show "Live now", "Test stream" or "Offline", or Kick's live thumbnail (`/api/live` → `thumbnail`) where Kick serves it to the device.

**Avatar initials.** Unless a channel has its own picture (a custom `avatar`, or `useKickAvatar`), the app draws a disc in the card's accent colour with initials taken from the streamer's name, sent by the CDN as `initials`: *Adin Ross* → AR, *bistecone* → BI. They always match the current line-up. The preview stops when focus moves to the YouTube row, when you leave the Live section, and before the full-screen player opens.

### Kick chat

While a Kick stream plays, its chat runs in a panel on the right and the picture shrinks to 960×540 beside it. Press **✱** (options) to hide or show the panel. The chat is read-only, because writing to it would need a Kick login. Streams without chat (HLS sources) and a CDN without Kick credentials play full screen, and ✱ then says why.

The chat uses Kick's **official developer API**. Kick delivers chat only as signed webhooks, so the CDN needs a public HTTPS address that points at one port. Setup:

1. On kick.com go to **Settings › Developer** and create an app. Tick the `events:subscribe` scope and switch on **Enable Webhooks**.
2. Expose **only the webhook port** (8789 by default), for example with `cloudflared tunnel --url http://localhost:8789` or `ngrok http 8789`. Set the app's webhook URL to `https://<tunnel host>/kick/webhook`. That port answers only signed `POST /kick/webhook` requests, so the admin, the API and the media stay on your LAN.
3. Open the admin **on this Mac** (`http://localhost:8787/admin` › Live › Kick chat), enter the client ID and secret, then press **Test credentials**. The secret is stored in `db.json`, which is git-ignored. The admin never shows it again, and other devices on the LAN can't change it.

How it works:

* **Subscribing.** When a TV opens a Kick channel, the CDN gets an app token (OAuth client credentials) and looks up the channel's `broadcaster_user_id`. It then subscribes the app to that channel's `chat.message.sent` event. Kick drops subscriptions after a day of failed deliveries, so the CDN checks the subscription again every 10 minutes while the channel is watched.
* **Signed webhooks.** Each webhook is checked against Kick's RSA signature (PKCS#1 v1.5, SHA-256, over `<message id>.<timestamp>.<body>`) using the key from `/public/v1/public-key`. Deliveries that fail the check are rejected with 401, and duplicates are ignored.
* **What the TV gets.** The CDN keeps the last 150 messages per channel and writes emotes as their names. The TV polls `GET /api/live/chat/<liveId>?since=<seq>` every 1.5 s. Status values: `ok`, `connecting`, `setup`, `none` or `error`, each with a `note`.
* **Admin endpoints.** `GET /api/admin/kick` returns the status: subscriptions, messages received, rejected deliveries and errors. `PUT /api/admin/kick` changes the settings (localhost only), and `POST /api/admin/kick/test` checks the credentials.

## YouTube Live

The Live screen has a **YouTube Live** row under the Kick channels: Sky News, NBC News, Jackson Hole and a cozy fireplace by default.

**NEXUS doesn't play or relay YouTube video.** Roku's player can't open YouTube links, and pulling the hidden stream out of YouTube breaks its terms. Each tile is a shortcut instead: OK makes the CDN send the Roku's External Control Protocol (port 8060) `launch/837?contentId=<video>&mediaType=live`, which opens the stream in the **official YouTube app** with YouTube's own player and ads. BACK in YouTube returns to the Roku home screen.

**Roku requirements:**
* The **YouTube** app is installed.
* **Settings › System › Advanced system settings › Control by mobile apps** is set to **Enabled**. With it off, the tile shows the setting to change.

The app sends the CDN its LAN address, and the CDN only sends commands to private (LAN) addresses. Titles and channel names come from YouTube's public oEmbed endpoint, and the CDN relays the thumbnails. Both are cached.

**Admin → Live → YouTube Live:** add, rename, hide or remove streams by pasting any watch, `youtu.be` or `/live/` link. In the simulator, OK shows "YouTube app isn't installed on this Roku", which confirms the CDN reached the device.

## Director and actor filmographies

**Discover → Director** lists every director credited in the catalogue (in-house *NEXUS Studio* titles are left out). Picking one shows everything they directed: films, shorts, TV films, and series where they directed episodes (with the episode count).

**Discover → Actor** works the same way for every cast member of the catalogue titles, using Wikidata's *cast member* credits (P161) and showing everything they appeared in. Picking an actor clears the Director filter, and the reverse.
* **Name matching:** to find the right person, the CDN looks up the catalogue title on Wikidata and matches the name against that title's cast list. This copes with misspelt names in the catalogue (e.g. "Brent Spinner" is found as Brent Spiner, and the header shows the Wikidata spelling) and with people who share a name.
* **Cast list cleanup:** "With X" credits become X, and "A and B" is split into two actors. The placeholder cast of in-house NEXUS Studio titles is left out.
* **New titles:** both lists are rebuilt from the catalogue every time Discover opens. Adding or editing a title in the admin also queues its new directors and actors for the background worker.

* **Left:** a cover grid, four per row, newest first (titles without a year last). A **NEXUS** badge marks titles you already have. Coloured dots under each cover show the streaming services it is listed on.
* **Right:** the focused title (cover, title, year, type and a short synopsis) and **Where to watch**. Press **OK** or **Right** to move into the list, choose a service, and press **OK**:
  * **NEXUS** opens the catalogue title's own details page (real playback).
  * A **streaming service** hands the title off to that channel on the Roku (see [Hand-off to other channels](#hand-off-to-other-channels)).
  * **Roku Search** opens Roku's own search on the title, which lists every channel it streams on.

### Hand-off to other channels

A Roku channel can't start another channel itself, so the app asks the CDN (`POST /api/handoff`, with the Roku's LAN address). The CDN then sends **Roku External Control Protocol** commands to that Roku on port 8060, the same route as the YouTube hand-off in Live:

1. `GET /query/apps` checks whether the channel is installed.
2. **Netflix and Tubi** get a direct deep link, `POST /launch/<channel>?contentId=<id>&mediaType=movie|series`, because Wikidata stores their ids in the format the channels use. The Roku opens that channel on the title.
3. **Prime Video, Disney+, Max, Hulu, Apple TV / iTunes, Paramount+ and Peacock** get `POST /search/browse?keyword=<title>&type=movie|tv-show&provider-id=<channel>&launch=true`. Roku's universal search finds the title and opens it in that channel. Wikidata's ids for these services aren't in the format their Roku channels expect.
4. **Channel not installed:** the TV says so and offers **OK → Channel Store**, which sends `POST /install/<channel>` to open the channel's store page.
5. **MUBI, Kanopy and Google TV** have no Roku channel id here, so they fall back to Roku Search.

The other channel takes over the screen, and NEXUS closes; reopen it from Home. The Roku must allow network control: **Settings → System → Advanced system settings → Control by mobile apps → Network access: Default** (or Permissive). The **BrightScript simulator** answers ECP but has no other channels; the CDN recognises it and the TV shows "The simulator can't open other channels" with the service's web link instead.

**Where the data comes from** (all public, no API keys):

* **Filmography, IMDb ids and streaming listings:** Wikidata (CC0) via the wikidata.org API (`haswbstatement:P57=<director>` or `haswbstatement:P161=<actor>`). Streaming listings are the Netflix / Prime Video / Disney+ / Max / Hulu / Apple TV / Paramount+ / Peacock / Tubi / MUBI / Kanopy / Google TV / iTunes ids that Wikidata editors record. They aren't checked against your region and can be out of date, so a listed service may not carry the title where you live (the search-based hand-off then shows Roku Search results instead). A licensed availability feed such as TMDB watch providers or JustWatch, keyed by the same IMDb ids, would be more precise.
* **Covers and synopses:** the lead image and the first sentences of each title's English Wikipedia article (`prop=pageimages|extracts`). When there is no article or no lead image, the CDN uses the title's Wikidata film poster, image or logo (from Wikimedia Commons) and its short Wikidata description. Covers are downloaded once into `cdn/data/dir_posters/` and served at `/dir/poster/<Qid>.img`. Older cache entries get synopses and another artwork attempt automatically.

**Caching and rate limits.** Filmographies are cached in `cdn/data/directors_cache.json` for 7 days. Actor entries are stored under `cast:<name>`. When the CDN starts, one background worker fills the cache for every catalogue director and then every actor, one request at a time. If Wikimedia answers HTTP 429, the CDN stops all requests for 5 minutes (or for the Retry-After time) instead of retrying, and the TV shows "Wikidata asked us to slow down". A person picked on the TV jumps to the front of the queue.

**Endpoints:** `GET /api/directors`, `GET /api/directors/filmography?name=<director>`, `GET /api/actors`, `GET /api/actors/filmography?name=<actor>`, `GET /dir/poster/<Qid>.img`.

## Image formats (automatic conversion)

Roku only draws **baseline JPEG, PNG, GIF and BMP**. Artwork saved from the web is often a progressive JPEG, WebP, JPEG XL, HEIC or AVIF, sometimes with a `.jpg` name, and that shows up as a blank space on the TV. The CDN handles this for you:

* **On upload** (admin → poster / backdrop): the CDN reads the image's real format from its contents. Anything Roku can't draw is re-encoded as a baseline JPEG, or a PNG if it has transparency, and scaled down to 1920 px on its longest side if it's bigger. The extension follows the format (`photo.webp` → `photo.jpg`), and the admin shows a "Converted …" note.
* **On startup**: images already in `cdn/media/images/` are checked once and fixed in place, keeping their names so catalogue paths stay valid.

The converter is `tools/roku_image.swift`, which uses macOS's own image decoders. The CDN builds it into `tools/build/roku_image` with `swiftc` the first time it's needed. Without macOS or `swiftc`, uploads still work, but the admin warns you that the image needs converting.

## Regenerating assets

```bash
swiftc -O tools/media_gen.swift -o /tmp/media_gen && /tmp/media_gen "$PWD" art
```

```bash
python3 tools/make_intro_sound.py
```

**Music for the demo ads and sample videos.** These are original analog-synth cues in the style of the *Blade Runner* score: detuned brass pads, filter swells, glassy bells, sequenced bass on tense titles, and a long reverb. Every sample video gets its own full-length score, and the mood follows the genre (Sci-Fi/Thriller is tense, Drama is warm, Animation is bright, Documentary is spacious).

```bash
python3 tools/make_ad_music.py && python3 tools/make_score.py && tools/add_music.sh
```

The silent originals are kept in `tools/build/ad-video-only/` and `tools/build/video-only/`. You can also use `tools/build/mux_audio <video.mp4> <music.m4a> <out.mp4>` to put music on your own clips.

Pass `video` instead of `art` to regenerate the demo videos and ads, or `catalog` to regenerate only the catalog clips. The intro sound's timings must match `roku/components/SplashIntro.brs`.

## Customising the look

The colours are defined in `Theme()` in `roku/components/Utils.brs` and as hex values in the component XML: dark beige `#1E1B17`, ochre `#C8A45C`, Bauhaus red `#B4553C` and blue `#46637F`. The fonts are Roku system fonts. To use your own, add a TTF under `roku/fonts/` and set `label.font.uri`.

## Test Environment (why a Roku app quits to Home)

`./build.sh --test` builds **`dist/NEXUS-TestApp.zip`**: a copy of the app (named "NEXUS Test Build": its channel icons carry a red TEST BUILD band, made by `tools/test_badge.swift`, and the launch animation shows TEST BUILD under the tagline) plus a hidden `TestAgent`
(`roku-test/`). It is built from a copy in `tools/build/testapp`, so `roku/`, `dist/NEXUS.zip` and
`dist/NEXUS-Roku.zip` are not touched; the normal builds never contain the agent. The working demo builds
are backed up in `Working Demo Versions/` (git-ignored, with SHA-256 checksums).

The CDN admin's **Test Environment** tab runs deliberate faults in the TestApp, grouped by the four causes,
and lists separately which tests reproduce on the simulator and which only on a Roku player:

| Cause | Simulator | Roku player |
|---|---|---|
| 1 BrightScript runtime error | crash while starting, invalid value, type mismatch, runaway recursion, late callback | the same five |
| 2 Out of memory | none (no memory limit) | full-size images, node leak, large JSON kept, images during playback |
| 3 Blocked screen (watchdog) | none (no watchdog: the screen freezes and comes back) | blocked while starting, busy loop, network call on the screen thread, cross-thread write storm |
| 4 Playback failure nobody handles | stream not found, broken segments | the same two, plus a second video decoder |

How a run works: the TestApp reports to `POST /api/test/beat` every second and receives the armed test in
the answer. The CDN records the device's debug console (port 8085) and, on a Roku, memory from the
developer ECP, then decides the result from the beats and `/query/active-app`: **quit to Home**,
**frozen**, or **kept running**. If the app stops in the BrightScript debugger, the CDN can type `bt`
and `var`, then `exit`. Logs are in `cdn/data/testlogs/` (git-ignored); each cause card shows how to
capture logs by hand on the simulator and on the player.

Notes:
* A Roku holds one sideloaded app, so installing the TestApp replaces NEXUS on the player. Reinstall the
  demo from `Working Demo Versions/` afterwards.
* The simulator doesn't start apps over ECP. For a start-up test, arm it and then reopen
  `NEXUS-TestApp.zip` (File › Open Recent). On a Roku the CDN relaunches the TestApp itself.
* Close any telnet session on port 8085 before a run, so the CDN can record the console.

## Troubleshooting

* **"Can't reach the NEXUS CDN"** on Home: check that the server is running, that the IP in `roku/config.json` is your Mac's current IP (rebuild if it changed), and that the macOS firewall allows Python. Press OK to retry.
* **No intro sound on a real Roku:** some firmware limits `SoundEffect` length. Switch to an `Audio` node in `SplashIntro.xml`.
* **A remote video doesn't play:** the remote host may block hotlinking. (Google's old public sample bucket now returns 403.) Use *Mirror remote → local CDN*, or upload the file.
* **Simulator quirks:** BrightScript Simulator cuts a row title to the width of that row's tiles, so a one-title row shows "Continue Wat…". A real Roku shows the full title.

## Up Next autoplay and scrubbing previews

* **Up Next:** 15 seconds before a series episode ends, a card shows the next episode with a countdown. When it reaches zero the next episode starts. OK plays it now; BACK cancels it, and the player then closes at the end. `GET /api/playback` includes a `next` object for every episode except a season's last.
* **Scrubbing previews:** LEFT/RIGHT (10s steps, speeding up on repeated presses) or REW/FF (3× steps) pause playback and show a thumbnail of that point. OK/PLAY jumps there; BACK cancels. OK on its own pauses or resumes.
* **Thumbnails:** the CDN makes one thumbnail every 10 seconds per video with `tools/trickplay.swift`. MP4 files are read with AVFoundation; MKV keyframes are found by `mkv.py` and decoded with VideoToolbox. Thumbnails are built in the background at startup and on first play, and stored in `cdn/data/trick/<key>/`. They're served at `/trick/<key>/NNNNN.jpg`, and `GET /api/playback` lists them under `trick`.
