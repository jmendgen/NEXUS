#!/bin/bash
# Build the NEXUS sideload package: dist/NEXUS.zip
#   ./build.sh                 -> CDN address = this Mac's LAN IP (works in the simulator AND on a real Roku)
#   ./build.sh 192.168.1.50    -> explicit CDN host
#   ./build.sh localhost       -> simulator-only build
set -euo pipefail
cd "$(dirname "$0")"
PORT="${NEXUS_PORT:-8787}"
HOST="${1:-}"
if [ -z "$HOST" ]; then
  HOST=$(python3 -c 'import socket;s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.connect(("10.255.255.255",1));print(s.getsockname()[0])' 2>/dev/null || echo "127.0.0.1")
fi
CDN="http://${HOST}:${PORT}"

[ -f roku/sounds/intro.wav ] || python3 tools/make_intro_sound.py

printf '{ "cdn": "%s" }\n' "$CDN" > roku/config.json
mkdir -p dist
rm -f dist/NEXUS.zip
(cd roku && zip -qr -9 ../dist/NEXUS.zip manifest config.json source components images sounds data -x '*.DS_Store')
echo "Built dist/NEXUS.zip  (CDN: $CDN)  $(du -h dist/NEXUS.zip | cut -f1)"
