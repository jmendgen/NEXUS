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
import urllib.error
import urllib.request

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8787/mcp"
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


for raw in sys.stdin:
    raw = raw.strip()
    if not raw:
        continue
    try:
        out = post(raw)
    except (urllib.error.URLError, OSError) as e:
        try:
            mid = json.loads(raw).get("id")
        except (ValueError, AttributeError):
            mid = None
        if mid is None:
            continue
        out = json.dumps({"jsonrpc": "2.0", "id": mid, "error": {
            "code": -32000, "message": f"NEXUS CDN not reachable at {URL} ({e}). Start it with: python3 cdn/server.py"}})
    if out:
        sys.stdout.write(out.strip() + "\n")
        sys.stdout.flush()
