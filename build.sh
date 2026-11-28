#!/bin/bash
# Build the NEXUS sideload package.
#   ./build.sh                 -> dist/NEXUS.zip       CDN = this Mac's LAN IP (simulator AND a real Roku)
#   ./build.sh 192.168.1.50    -> dist/NEXUS.zip       explicit CDN host
#   ./build.sh localhost       -> dist/NEXUS.zip       simulator-only build
#   ./build.sh --roku [host]   -> dist/NEXUS-Roku.zip  package for the Roku player (LAN address only,
#                                                     never localhost)
# The zip being replaced is first copied to dist/backup/<name>-<date>.zip.
set -euo pipefail
cd "$(dirname "$0")"
PORT="${NEXUS_PORT:-8787}"
TARGET="any"
if [ "${1:-}" = "--roku" ]; then
  TARGET="roku"
  shift
fi
HOST="${1:-}"
if [ -z "$HOST" ]; then
  HOST=$(python3 -c 'import socket;s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.connect(("10.255.255.255",1));print(s.getsockname()[0])' 2>/dev/null || echo "127.0.0.1")
fi
if [ "$TARGET" = "roku" ]; then
  case "$HOST" in
    localhost|127.*|::1) echo "A Roku can't reach '$HOST': pass this Mac's LAN address (./build.sh --roku 192.168.x.y)" >&2; exit 1 ;;
  esac
fi
CDN="http://${HOST}:${PORT}"
OUT="dist/NEXUS.zip"
[ "$TARGET" = "roku" ] && OUT="dist/NEXUS-Roku.zip"

[ -f roku/sounds/intro.wav ] || python3 tools/make_intro_sound.py

mkdir -p dist/backup
if [ -f "$OUT" ]; then
  cp -p "$OUT" "dist/backup/$(basename "$OUT" .zip)-$(date -r "$OUT" +%Y%m%d-%H%M).zip"
fi
# Dolby audio: the app asks the player (CanDecodeAudio ac3) and falls back to the CDN's AAC copy
# when it can't decode AC3; many Roku players only pass Dolby through to the TV, so keep "auto"
COMPAT="auto"
printf '{ "cdn": "%s", "target": "%s", "compatAudio": "%s" }\n' "$CDN" "$TARGET" "$COMPAT" > roku/config.json
rm -f "$OUT"
(cd roku && zip -qr -9 "../$OUT" manifest config.json source components images sounds data -x '*.DS_Store')
echo "Built $OUT  (CDN: $CDN, target: $TARGET)  $(du -h "$OUT" | cut -f1)"
