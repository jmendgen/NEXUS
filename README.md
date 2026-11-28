# NEXUS — Roku VOD channel + local CDN with dynamic ad insertion and agentic title recommendation.

```
roku/            BrightScript / SceneGraph channel source (1280x720 UI, plays 1080p)
cdn/             NEXUS CDN: Python 3 standard library only, nothing to install
  server.py      origin + catalog API + ad decisioning + Kick live resolver + admin
  admin/         web admin UI  ->  http://localhost:8787/admin
  data/db.json   live database (created from seed.json on first start)
  media/         videos/, ads/, images/   (served with HTTP Range support)
tools/           media_gen.swift (artwork, logo letters, demo 1080p videos/ads)
                 make_intro_sound.py (synthesised intro cue)
build.sh         builds dist/NEXUS.zip for sideloading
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
4. On a real Roku: enable developer mode, open `http://<roku-ip>`, and upload `dist/NEXUS.zip`.

If you only use the simulator on this Mac, `./build.sh localhost` also works.

## The app

* **Intro (5 s):** dark blue screen. Each NEXUS letter spins on its vertical axis and locks into place in turn, with an echoed sci‑fi ping. When the title is complete you hear a trumpet chord, a cymbal crash and a timpani hit, followed by a light flash and a slow push‑in. Press OK to skip.
* **Layout:** side navigation on the left (1/5, 256 px) with Bauhaus icons (■ Home, ▲ Discover, ● Live) and content on the right (4/5).
* **Home:** a hero area showing metadata for the focused title, and rows for Continue Watching (saved on the device), the agent's Recommended row, My List, the agent's "Just added" announcement, Popular, Movies, Popular Series, Featured Movies and New Arrivals.
* **Discover:** four dropdowns: Type (Movie / Series / Livestream), Show (Popular / New / Featured), Genre and Director. Results appear in a poster grid; picking a director switches to that director's complete filmography (see [Director filmographies](#director-filmographies-demo)).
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

## Streaming statistics

**On the TV: "Stats for nerds".** During playback, press **UP** to show or hide it (in Retro TV, where Up/Down flip channels, use **✱**). It updates every second:

| Row | Shows |
|---|---|
| Resolution / Codecs / Format | e.g. `1920×1080 · 23.98 fps`, `H.264 · AAC 2ch`, `MKV · Matroska (progressive)` |
| Bitrate | Rendition bitrate (device) or the file's average bitrate (CDN) |
| Throughput | Measured bitrate (device), or what the CDN is sending *to this device* right now, plus MB delivered |
| Buffer | Buffer % (device), plus rebuffer count and total stall time (counted by the app) |
| Startup | Time to first frame |
| Source | Local CDN · simulator AAC copy · live relay · Internet Archive · Kick, plus the API round-trip time |
| Playback / Ads / Subtitles | Position and state · ad format, next break, ads served · subtitle track and cue count |

Plus a throughput **sparkline** for the last 60 seconds. Values tagged *(device)* come from the Roku Video node, and a real Roku fills all of them. Values tagged *(CDN)* are measured by the CDN or read from the media file, so they also work in BrightScript Simulator, which leaves most device fields empty. Anything unavailable shows as `n/a`; nothing is invented.

**In the admin page: Monitor tab.** Live (1 s) panels for current CDN throughput, active streams, devices, data served and ad impressions in the last minute. A **throughput chart** covers the last 3 minutes and an **ad impressions per minute** chart the last 30 minutes. Tables list **active streams** (device, title, type, rate, data sent, duration) and **bytes served per title**. `cdn/meter.py` counts every byte sent for video, audio, ads and the live relays, and the data feeds `GET /api/admin/live-stats` and `GET /api/stats/client`.

## Agentic recommendations (MCP)

The CDN has an **MCP server** at `http://localhost:8787/mcp` (Streamable HTTP, JSON responses, standard library only). It doesn't run an AI itself: you connect an MCP client, ask it to refresh recommendations, and it publishes a **Recommended for you** row that the app shows on Home (badged **AI**, with the agent's reason under the banner title).

**Connect a client**

- Claude Code: `claude mcp add --transport http nexus http://localhost:8787/mcp`
- Claude Desktop (local servers only): add to `claude_desktop_config.json`
  `"nexus": { "command": "python3", "args": ["<project>/cdn/mcp_stdio.py", "http://localhost:8787/mcp"] }`

Then ask *"Refresh the NEXUS recommendations"*, or use the server's `refresh_recommendations` or `daily_refresh` prompt.

**Tools:**
* **Per viewer:** `list_viewers`, `get_viewer_profile` (history, finished / in progress / abandoned, thumbs up/down, My List, parental limit, genre and director affinity), `search_catalog` (with `exclude_finished_by` it also drops thumbs-down titles and titles above the viewer's limit), `get_title`, `get_trending`, `publish_recommendations` (validates every id and refuses titles above the viewer's limit), `clear_recommendations`.
* **Home announcement:** `list_new_titles` (added in the last N days, and whether each is already announced), `publish_announcement` (a "New on NEXUS" row on every viewer's Home with a blurb per title, shown for 7 days by default, banner kicker JUST ADDED), `clear_announcement`.
* **Retro TV picks:** `get_retro_guide` (upcoming programmes per channel), `publish_retro_picks` (one programme per channel, matched by its start time). Picks show as ✦ in the guide and with the reason in the info panel, and expire when the programme ends.

**Daily refresh:** the CDN never runs an AI, so the schedule lives in the client. A Claude scheduled task, **NEXUS daily recommendations refresh** (`~/.claude/scheduled-tasks/nexus-daily-refresh/`), runs every morning at about 06:00: it refreshes every viewer's row, announces anything new from the past week and sets Retro TV picks. It runs while the Claude app is open (or on its next launch) and needs the CDN running. Edit or run it from **Scheduled** in the Claude sidebar.

**Where the data comes from:** each Roku gets a viewer id on first launch (stored in its registry). While a film or episode plays, the app reports progress to `POST /api/watch` every 30 s, on BACK and when it finishes; history is kept in `cdn/data/viewers.json`. Home re-checks every 20 s, so a newly published row appears without restarting the app.

**Admin → Agents** shows the endpoint, connected clients, each viewer's history, My List, thumbs and parental status (with a **Reset PIN & limit** button), the published rows (with a Clear button), the current announcement and Retro TV picks, and a live log of the agent's tool calls.

## My List, ratings and parental controls

Everything here is stored per TV (viewer id) on the CDN, in `cdn/data/viewers.json`.

* **My List and thumbs:** on a title's page, press DOWN for **MY LIST**, **LIKE** and **DISLIKE** (press again to undo). My List appears as a row on Home. Thumbs feed the agent: likes count as a strong taste signal, and disliked titles are never recommended.
* **Parental controls:** **Settings** in the side menu. Choose a rating limit (OFF, G, PG, PG-13 or PG-16; PG-18 is the top rating, so OFF covers it). Titles above the limit disappear from Home, Discover, My List, the announcement and the agent's picks, and `/api/titles` and `/api/playback` refuse them for that TV.
* **PIN:** the first time you set a limit you choose a 4-digit PIN (UP/DOWN change a digit, LEFT/RIGHT move, OK enters). After that the PIN is needed to change the limit. The CDN keeps only a salted PBKDF2 hash, and five wrong PINs lock entry for five minutes. Forgot it? Use **Reset PIN & limit** in Admin → Agents.
* Limits apply per TV, not per person: NEXUS has no user profiles yet.

Security: the endpoint rejects browser requests from non-local origins (DNS-rebinding guard), but like the admin page it is reachable from your LAN, so only run the CDN on a network you trust.

## Music (Grateful Dead live recordings)

**Music** in the side menu shows **5 random live shows** from the Internet Archive's [Grateful Dead collection](https://archive.org/details/GratefulDead), which holds about 18,500 shows. A new set is picked each day from the collection's most-played recordings. Each card shows the Steal Your Face artwork, the date, venue and city, the recording source (SBD soundboard, AUD audience or MTX matrix), the track count and the running time.

**Player:** a minimalist full-screen player with the logo, the show details, the band photo from the collection's artwork, the setlist, the current track with progress, and a **24-bar spectrum display** with peak caps and a reflection, coloured blue, ochre and red from bass to treble.
* **OK** plays/pauses, or plays the highlighted setlist track. **Left/Right** skips tracks, **Up/Down** browses the setlist, **FF/RW** jumps 30 seconds, and **Back** returns. Tracks advance automatically.
* **Spectrum:** Roku's Audio node doesn't give apps the audio samples, so the **CDN analyses each track when it starts**. `cdn/music.py` decodes it with macOS `afconvert` and runs an FFT into 24 log-spaced bands at 10 fps. The app syncs the bars to the playback position. Until a track's analysis is ready (about 10 seconds), the bars animate in a simulated pattern and the label says so. Only the band data is kept, in `cdn/data/spectrum/`.
* **Audio:** streamed through a CDN relay with seeking support (`/api/music/stream/<track>.mp3?u=…`), restricted to the listed shows' tracks.
* **Artwork:** the collection's own images (logo and band photos), cached once in `cdn/media/images/music/`.

**Licence note:** the Grateful Dead allow free, **non-commercial** streaming of these recordings, and soundboards are stream-only. So the Music section carries **no ads**, and the audio is never stored. To pick a new set immediately, send `POST /api/admin/music/refresh`.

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

## YouTube Live

The Live screen has a **YouTube Live** row under the Kick channels: Sky News, NBC News, Jackson Hole and a cozy fireplace by default.

**NEXUS doesn't play or relay YouTube video.** Roku's player can't open YouTube links, and pulling the hidden stream out of YouTube breaks its terms. Each tile is a shortcut instead: OK makes the CDN send the Roku's External Control Protocol (port 8060) `launch/837?contentId=<video>&mediaType=live`, which opens the stream in the **official YouTube app** with YouTube's own player and ads. BACK in YouTube returns to the Roku home screen.

**Roku requirements:**
* The **YouTube** app is installed.
* **Settings › System › Advanced system settings › Control by mobile apps** is set to **Enabled**. With it off, the tile shows the setting to change.

The app sends the CDN its LAN address, and the CDN only sends commands to private (LAN) addresses. Titles and channel names come from YouTube's public oEmbed endpoint, and the CDN relays the thumbnails. Both are cached.

**Admin → Live → YouTube Live:** add, rename, hide or remove streams by pasting any watch, `youtu.be` or `/live/` link. In the simulator, OK shows "YouTube app isn't installed on this Roku", which confirms the CDN reached the device.

## Director filmographies (demo)

**Discover → Director** lists every director credited in the catalogue (in-house *NEXUS Studio* titles are left out). Picking one shows everything they directed: films, shorts, TV films, and series where they directed episodes (with the episode count).

* **Left:** a cover grid, oldest first. A **NEXUS** badge marks titles you already have. Coloured dots under each cover show the streaming services it is listed on.
* **Right:** the focused title (cover, title, year, type and a short synopsis) and **Where to watch**. Press **OK** or **Right** to move into the list, choose a service, and press **OK**:
  * **NEXUS** opens the catalogue title's own details page (real playback).
  * Any streaming service shows a **demo hand-off** screen with the deep link it would send, e.g. Roku ECP `POST /launch/12?contentId=…` for Netflix. Nothing is actually launched.
  * **Roku Search** shows the Roku-wide search that would be sent.

**Where the data comes from** (all public, no API keys):

* **Filmography, IMDb ids and streaming listings:** Wikidata (CC0) via the wikidata.org API (`haswbstatement:P57=<director>`). Streaming listings are the Netflix / Prime Video / Disney+ / Max / Hulu / Apple TV / Paramount+ / Peacock / Tubi / MUBI / Kanopy / Google TV / iTunes ids that Wikidata editors record. They are region-agnostic and can be out of date, so treat them as demo data. A production build would use a licensed availability feed such as TMDB watch providers or JustWatch, keyed by the same IMDb ids.
* **Covers and synopses:** the lead image and the first sentences of each title's English Wikipedia article (`prop=pageimages|extracts`). When there is no article or no lead image, the CDN uses the title's Wikidata film poster, image or logo (from Wikimedia Commons) and its short Wikidata description. Covers are downloaded once into `cdn/data/dir_posters/` and served at `/dir/poster/<Qid>.img`. Older cache entries get synopses and another artwork attempt automatically.

**Caching and rate limits.** Filmographies are cached in `cdn/data/directors_cache.json` for 7 days. When the CDN starts, one background worker fills the cache for every catalogue director, one request at a time. If Wikimedia answers HTTP 429, the CDN stops all requests for 5 minutes (or for the Retry-After time) instead of retrying, and the TV shows "Wikidata asked us to slow down". A director picked on the TV jumps to the front of the queue.

**Endpoints:** `GET /api/directors`, `GET /api/directors/filmography?name=<director>`, `GET /dir/poster/<Qid>.img`.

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
