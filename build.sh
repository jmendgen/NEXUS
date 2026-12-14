#!/bin/bash
# Build the NEXUS sideload package.
#   ./build.sh                 -> dist/NEXUS.zip       CDN = this Mac's LAN IP (simulator AND a real Roku)
#   ./build.sh 192.168.1.50    -> dist/NEXUS.zip       explicit CDN host
#   ./build.sh localhost       -> dist/NEXUS.zip       simulator-only build
#   ./build.sh --roku [host]   -> dist/NEXUS-Roku.zip  package for the Roku player (LAN address only,
#                                                     never localhost)
#   ./build.sh --test [host]   -> dist/NEXUS-TestApp.zip  fault-injection build for the CDN's Test Environment
#                                                     (a copy of the app plus roku-test/; roku/ is not changed)
#   ./build.sh --profiles [host] -> dist/Nexus-UserProfiles.zip  user profiles on (Who's watching?, Kids)
# The zip being replaced is first copied to dist/backup/<name>-<date>.zip.
set -euo pipefail
cd "$(dirname "$0")"
PORT="${NEXUS_PORT:-8787}"
TARGET="any"
if [ "${1:-}" = "--roku" ]; then
  TARGET="roku"
  shift
elif [ "${1:-}" = "--test" ]; then
  TARGET="test"
  shift
elif [ "${1:-}" = "--profiles" ]; then
  TARGET="profiles"
  shift
fi
HOST="${1:-}"
if [ -z "$HOST" ]; then
  HOST=$(python3 -c 'import socket;s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.connect(("10.255.255.255",1));print(s.getsockname()[0])' 2>/dev/null || echo "127.0.0.1")
fi
if [ "$TARGET" = "roku" ] || [ "$TARGET" = "test" ]; then
  case "$HOST" in
    localhost|127.*|::1) echo "A Roku can't reach '$HOST': pass this Mac's LAN address (./build.sh --roku 192.168.x.y)" >&2; exit 1 ;;
  esac
fi
CDN="http://${HOST}:${PORT}"
OUT="dist/NEXUS.zip"
[ "$TARGET" = "roku" ] && OUT="dist/NEXUS-Roku.zip"
[ "$TARGET" = "test" ] && OUT="dist/NEXUS-TestApp.zip"
[ "$TARGET" = "profiles" ] && OUT="dist/Nexus-UserProfiles.zip"

[ -f roku/sounds/intro.wav ] || python3 tools/make_intro_sound.py

mkdir -p dist/backup
if [ -f "$OUT" ]; then
  cp -p "$OUT" "dist/backup/$(basename "$OUT" .zip)-$(date -r "$OUT" +%Y%m%d-%H%M).zip"
fi
# Dolby audio: the app asks the player (CanDecodeAudio ac3) and falls back to the CDN's AAC copy
# when it can't decode AC3; many Roku players only pass Dolby through to the TV, so keep "auto"
COMPAT="auto"
if [ "$TARGET" = "test" ]; then
  # build from a copy: the app as it is, plus the TestAgent (MainScene gets one extra child)
  STAGE="tools/build/testapp"
  rm -rf "$STAGE" && mkdir -p "$STAGE"
  (cd roku && cp -R manifest source components images sounds data "../$STAGE/")
  cp roku-test/components/* "$STAGE/components/"
  cp roku-test/images/* "$STAGE/images/"          # channel icons with a TEST BUILD band (tools/test_badge.swift)
  python3 - "$STAGE" <<'PY'
import sys, re
d = sys.argv[1]
p = d + "/components/MainScene.xml"
s = open(p).read()
i = s.rindex("  </children>")
s = s[:i] + '    <TestAgent id="testAgent"/>\n' + s[i:]
open(p, "w").write(s)
p = d + "/manifest"
s = open(p).read()
s = re.sub(r"(?m)^title=.*$", "title=NEXUS Test Build", s)
open(p, "w").write(s)
# the launch animation: TEST BUILD in red under the tagline (fades in with it)
p = d + "/components/SplashIntro.xml"
s = open(p).read()
tag = '<Label id="tag" width="1280" horizAlign="center" color="0x9FB4DCFF" text="S T R E A M I N G     N E T W O R K"/>'
assert tag in s
s = s.replace(tag, tag + '\n        <Label id="testTag" translation="[0,40]" width="1280" horizAlign="center" color="0xE0705AFF" '
                        'font="font:MediumBoldSystemFont" text="T E S T     B U I L D"/>')
open(p, "w").write(s)
PY
  printf '{ "cdn": "%s", "target": "test", "compatAudio": "%s", "testMode": true, "profiles": true }\n' "$CDN" "$COMPAT" > "$STAGE/config.json"
  rm -f "$OUT"
  (cd "$STAGE" && zip -qr -9 "../../../$OUT" manifest config.json source components images sounds data -x '*.DS_Store')
  echo "Built $OUT  (CDN: $CDN, target: test, from a copy of roku/ + roku-test/)  $(du -h "$OUT" | cut -f1)"
  exit 0
fi
if [ "$TARGET" = "profiles" ]; then
  # user profiles (Who's watching?, Kids profiles): built from a copy so roku/config.json keeps the normal build's
  STAGE="tools/build/profiles"
  rm -rf "$STAGE" && mkdir -p "$STAGE"
  (cd roku && cp -R manifest source components images sounds data "../$STAGE/")
  printf '{ "cdn": "%s", "target": "any", "compatAudio": "%s", "profiles": true }\n' "$CDN" "$COMPAT" > "$STAGE/config.json"
  rm -f "$OUT"
  (cd "$STAGE" && zip -qr -9 "../../../$OUT" manifest config.json source components images sounds data -x '*.DS_Store')
  echo "Built $OUT  (CDN: $CDN, target: profiles)  $(du -h "$OUT" | cut -f1)"
  exit 0
fi
printf '{ "cdn": "%s", "target": "%s", "compatAudio": "%s", "profiles": true }\n' "$CDN" "$TARGET" "$COMPAT" > roku/config.json
rm -f "$OUT"
(cd roku && zip -qr -9 "../$OUT" manifest config.json source components images sounds data -x '*.DS_Store')
echo "Built $OUT  (CDN: $CDN, target: $TARGET)  $(du -h "$OUT" | cut -f1)"
