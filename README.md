# NEXUS — Roku VOD channel + local CDN with dynamic ad insertion

```
roku/            BrightScript / SceneGraph channel source (1280x720 UI, plays 1080p)
cdn/             NEXUS CDN: Python 3 standard library only, nothing to install
  server.py      origin + catalog API + ad decisioning + Kick live resolver + admin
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
* **Home:** a hero area showing metadata for the focused title, and rows for Continue Watching (saved on the device), the agent's Recommended row, My List, the agent's "Just added" announcement, Popular, Movies, Popular Series, Featured Movies and New Arrivals.
* **Discover:** four dropdowns: Type (Movie / Series / Livestream), Genre, Director and Actor. Results appear in a poster grid; picking a director or an actor switches to that person's complete filmography (see [Director and actor filmographies](#director-and-actor-filmographies)); titles you don't have can be handed off to Netflix, Prime Video, Disney+ and other channels on the Roku.
* **Retro TV / Nexus TV:** programme guides (EPG) for free classic channels and ten computer & tech TV channels (1980s–2010s); OK watches live, UP / DOWN flips channels.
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
* Roku players and BrightScript Simulator have **one video decoder**, so a second video can't play on top. Instead, `tools/ad_sprites.swift` turns each ad into a **10 fps flip-book**: 640×360 frames on 1920×1080 JPEG sprite sheets, about 1.6 MB per 10-second ad, stored in `cdn/media/ads/sprites/<ad>/`. The CDN makes these automatically when it starts and whenever an ad is uploaded.

**Why client-side and not server-side stitching (SSAI)?** True SSAI rewrites HLS playlists and inserts ad segments with `#EXT-X-DISCONTINUITY`. That requires every title and ad to be packaged as HLS, which needs ffmpeg (not installed on this Mac). The server's API is already split so SSAI can be added later: run `brew install ffmpeg`, package titles to HLS, and add a manifest‑stitching endpoint that uses the same `build_ad_schedule()` decisions.

## Smart ad rotation and skippable ads

Set **Rotation** to **smart** on the Rules tab, then open **Targeting** under each ad on the Ads tab. The picker ([cdn/adrank.py](cdn/adrank.py)) runs every time a schedule is built:

1. **Hard rules**: campaign dates; lowest audience rating (the stricter of the title's rating and the viewer's parental limit, so a kids profile never gets an alcohol ad); genres the ad must never appear next to; a daily cap per viewer; one ad per competitor group in each break.
2. **Score** = weight × (1 + genre fit + tone fit + pacing towards an impression goal − repetition today). A weighted random draw then picks the ads, so the best fits win most often but every allowed ad still gets airtime.

**Why this ad?** on the Ads tab shows, for any title and viewer, each ad's chance in the draw and why others are blocked (`GET /api/admin/ads/explain?title=&viewer=`).

**Skippable ads**: set *Skippable after* (seconds) for an ad. On the TV, a "Skip in 5" chip counts down and then OK skips the ad. This works for full-screen breaks and for picture-in-picture ads (the chip sits beside the PIP window). The app reports `impression`, quartiles, `complete` and `skip` (with the second it happened) to `/api/track`. VAST adds `skipoffset` and the same tracking events for RAF.

**Engagement** (Ads tab) = how much of the skippable part viewers watched: 0% means skipped the moment it was allowed, 100% means watched to the end. Phase 2 will feed this back into the score so ads that get skipped are shown less often.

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

## Retro TV (FAST channels)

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

**Admin → Retro TV:** rename, renumber, recolour or disable channels; change the archive collections, search terms and minimum/maximum programme length; **pin** or **exclude** specific archive items by identifier; and **rebuild** a line-up.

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

* **Licences:** Nexus TV never inserts ads and streams straight from archive.org (nothing is downloaded
  or re-hosted). Channels 4–10 only take items with a Creative Commons licence; most are BY-NC-SA, which
  is fine without ads. *Computer Chronicles* and *Net Cafe* come from the collection the Internet Archive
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
* **Retro TV and Nexus TV picks:** `get_retro_guide` (upcoming programmes per channel), `publish_retro_picks` (one programme per channel, matched by its start time). Both take `guide`: `retro` (default) or `nexustv`. Each guide keeps its own picks, so publishing one doesn't replace the other. Picks show as ✦ in the guide and with the reason in the info panel, and expire when the programme ends. The `daily_refresh` prompt covers both guides. MCP clients load the tool list when they connect, so reconnect (or restart Claude Desktop) to see the `guide` option.

**Daily refresh:** the CDN never runs an AI, so the schedule lives in the client. A Claude scheduled task, **NEXUS daily recommendations refresh** (`~/.claude/scheduled-tasks/nexus-daily-refresh/`), runs every morning at about 06:00: it refreshes every viewer's row, announces anything new from the past week and sets Retro TV picks (the task predates Nexus TV; add a `guide="nexustv"` step to it, or run the `daily_refresh` prompt, which covers both). It runs while the Claude app is open (or on its next launch) and needs the CDN running. Edit or run it from **Scheduled** in the Claude sidebar.

**Where the data comes from:** each Roku gets a viewer id on first launch (stored in its registry). While a film or episode plays, the app reports progress to `POST /api/watch` every 30 s, on BACK and when it finishes; history is kept in `cdn/data/viewers.json`. Home re-checks every 20 s, so a newly published row appears without restarting the app.

**Admin → Agents** shows the endpoint, connected clients, each viewer's history, My List, thumbs and parental status (with a **Reset PIN & limit** button), the published rows (with a Clear button), the current announcement and Retro TV picks, and a live log of the agent's tool calls.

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

* **Left:** a cover grid, oldest first. A **NEXUS** badge marks titles you already have. Coloured dots under each cover show the streaming services it is listed on.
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

## Troubleshooting

* **"Can't reach the NEXUS CDN"** on Home: check that the server is running, that the IP in `roku/config.json` is your Mac's current IP (rebuild if it changed), and that the macOS firewall allows Python. Press OK to retry.
* **No intro sound on a real Roku:** some firmware limits `SoundEffect` length. Switch to an `Audio` node in `SplashIntro.xml`.
* **A remote video doesn't play:** the remote host may block hotlinking. (Google's old public sample bucket now returns 403.) Use *Mirror remote → local CDN*, or upload the file.
* **Simulator quirks:** BrightScript Simulator cuts a row title to the width of that row's tiles, so a one-title row shows "Continue Wat…". A real Roku shows the full title.

## Up Next autoplay and scrubbing previews

* **Up Next:** 15 seconds before a series episode ends, a card shows the next episode with a countdown. When it reaches zero the next episode starts. OK plays it now; BACK cancels it, and the player then closes at the end. `GET /api/playback` includes a `next` object for every episode except a season's last.
* **Scrubbing previews:** LEFT/RIGHT (10s steps, speeding up on repeated presses) or REW/FF (3× steps) pause playback and show a thumbnail of that point. OK/PLAY jumps there; BACK cancels. OK on its own pauses or resumes.
* **Thumbnails:** the CDN makes one thumbnail every 10 seconds per video with `tools/trickplay.swift`. MP4 files are read with AVFoundation; MKV keyframes are found by `mkv.py` and decoded with VideoToolbox. Thumbnails are built in the background at startup and on first play, and stored in `cdn/data/trick/<key>/`. They're served at `/trick/<key>/NNNNN.jpg`, and `GET /api/playback` lists them under `trick`.
