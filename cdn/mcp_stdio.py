#!/usr/bin/env python3
"""stdio <-> HTTP bridge for the NEXUS MCP endpoint, for MCP clients that only launch local
(stdio) servers, such as Claude Desktop. Standard library only.

    python3 cdn/mcp_stdio.py [http://localhost:8787/mcp]

Claude Desktop (claude_desktop_config.json):
    "mcpServers": { "nexus": { "command": "python3",
                               "args": ["/path/to/cdn/mcp_stdio.py", "http://localhost:8787/mcp"] } }
"""
import json
import sys
import time
import urllib.error
import urllib.request

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8787/mcp"
RETRY_SECONDS = 30      # ride out a CDN restart (a few seconds) instead of failing the client's request
session = ""


def post(line):
    global session
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if session:
        headers["Mcp-Session-Id"] = session
    req = urllib.request.Request(URL, data=line.encode("utf-8"), headers=headers, method="POST")
    with urllib.request.urlopen(req, timeout=60) as r:
        session = r.headers.get("Mcp-Session-Id") or session
        return r.read().decode("utf-8") if r.status != 202 else ""


def post_retrying(line):
    """POST, retrying while the CDN is unreachable (e.g. restarting). HTTP errors are not retried."""
    deadline = time.time() + RETRY_SECONDS
    delay = 0.5
    while True:
        try:
            return post(line)
        except urllib.error.HTTPError:
            raise
        except (urllib.error.URLError, OSError):
            if time.time() + delay > deadline:
                raise
            time.sleep(delay)
            delay = min(delay * 2, 4)


for raw in sys.stdin:
    raw = raw.strip()
    if not raw:
        continue
    try:
        out = post_retrying(raw)
    except (urllib.error.URLError, OSError) as e:
        try:
            mid = json.loads(raw).get("id")
        except (ValueError, AttributeError):
            mid = None
        if mid is None:
            continue
        out = json.dumps({"jsonrpc": "2.0", "id": mid, "error": {
            "code": -32000, "message": f"NEXUS CDN not reachable at {URL} after {RETRY_SECONDS} s ({e}). "
                                       "Start it with: python3 cdn/server.py"}})
    if out:
        sys.stdout.write(out.strip() + "\n")
        sys.stdout.flush()
