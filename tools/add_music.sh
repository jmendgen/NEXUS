#!/bin/bash
# Put the generated music onto the demo ads and sample videos.
#   tools/add_music.sh            (run tools/make_ad_music.py and tools/make_score.py first)
# Silent originals are kept in tools/build/*-video-only/ so this can be re-run safely.
set -euo pipefail
cd "$(dirname "$0")/.."
MUX=tools/build/mux_audio
[ -x "$MUX" ] || swiftc -O tools/mux_audio.swift -o "$MUX" 2>/dev/null

mux_dir() {  # $1 media dir, $2 music dir, $3 backup dir
  mkdir -p "$3"
  for wav in "$2"/*.wav; do
    [ -e "$wav" ] || continue
    name=$(basename "$wav" .wav)
    video="$1/$name.mp4"
    [ -f "$video" ] || continue
    [ -f "$3/$name.mp4" ] || cp "$video" "$3/$name.mp4"          # back up the silent original once
    afconvert -f m4af -d aac -b 192000 "$wav" "$2/$name.m4a"
    "$MUX" "$3/$name.mp4" "$2/$name.m4a" "$video"
  done
}

mux_dir cdn/media/ads    tools/build/ad-music tools/build/ad-video-only
mux_dir cdn/media/videos tools/build/score    tools/build/video-only
echo "done"
