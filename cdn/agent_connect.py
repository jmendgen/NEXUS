"""Connect Claude to the NEXUS recommendation agent from the admin page (Agents tab).

* Agent connections on/off: settings.mcpEnabled (default on). Off = the CDN's /mcp endpoint answers
  every request with an error, so no MCP client can read viewers or publish rows.
* Claude Desktop: adds / updates / removes the "nexus" entry in
  ~/Library/Application Support/Claude/claude_desktop_config.json (stdio bridge cdn/mcp_stdio.py ->
  http://localhost:<port>/mcp). The previous file is kept as claude_desktop_config.json.nexus-backup.
  Claude Desktop reads the file at start, so it has to be quit and reopened.
* Claude Code: registers "nexus" for every Claude Code session (user scope) with the claude command
  (`claude mcp add --scope user --transport http nexus <url>`), found on PATH or inside the Claude app.
  Read-only status comes from ~/.claude.json (user scope and this project's local scope).

These change applications on this Mac, so server.py only accepts the write actions from the Mac itself.
"""
import glob
import json
import os
import shutil
import socket
import subprocess
import sys
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BRIDGE = os.path.join(HERE, "mcp_stdio.py")
DESKTOP_CONFIG = os.path.expanduser("~/Library/Application Support/Claude/claude_desktop_config.json")
CODE_CONFIG = os.path.expanduser("~/.claude.json")
NAME = "nexus"


def endpoint(port):
    return f"http://localhost:{port}/mcp"


def own_addresses():
    """Addresses of this Mac: loopback names plus its LAN address(es)."""
    out = {"localhost", "127.0.0.1", "::1"}
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        out.add(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        out.update(socket.gethostbyname_ex(socket.gethostname())[2])
    except OSError:
        pass
    return out


def reaches_this_cdn(url, port):
    """True if `url` is this CDN's MCP endpoint by any of this Mac's addresses (localhost or LAN IP)."""
    try:
        u = urllib.parse.urlparse(url)
    except ValueError:
        return False
    return u.path.rstrip("/") == "/mcp" and (u.port or 80) == int(port) and (u.hostname or "") in own_addresses()


def python_path():
    return shutil.which("python3") or sys.executable


def claude_cli():
    """The claude command: on PATH, else the copy bundled with the Claude desktop app (newest)."""
    p = shutil.which("claude")
    if p:
        return p
    found = sorted(glob.glob(os.path.expanduser(
        "~/Library/Application Support/Claude/claude-code/*/*/claude.app/Contents/MacOS/claude")), key=os.path.getmtime)
    return found[-1] if found else None


# ------------------------------------------------------------------ status
def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def desktop_status(port):
    cfg = _read_json(DESKTOP_CONFIG)
    if cfg is None:
        return {"installed": os.path.isdir(os.path.dirname(DESKTOP_CONFIG)), "connected": False,
                "note": "Claude Desktop config not found"}
    e = (cfg.get("mcpServers") or {}).get(NAME)
    if not e:
        return {"installed": True, "connected": False, "note": "not set up"}
    args = e.get("args") or []
    url = args[1] if len(args) > 1 else ""
    ok_bridge = bool(args) and os.path.abspath(args[0]) == BRIDGE
    current = ok_bridge and reaches_this_cdn(url, port) and os.path.exists(e.get("command", ""))
    host = urllib.parse.urlparse(url).hostname or ""
    if current:
        note = "set up" if host in ("localhost", "127.0.0.1", "::1") else f"set up via this Mac's network address ({host})"
    elif ok_bridge and not os.path.exists(e.get("command", "")):
        note = "set up, but its Python path no longer exists"
    else:
        note = "set up for another address: " + url if ok_bridge else "set up differently"
    return {"installed": True, "connected": True, "current": current, "url": url, "command": e.get("command", ""),
            "note": note}


def code_status(port):
    cfg = _read_json(CODE_CONFIG) or {}
    user = (cfg.get("mcpServers") or {}).get(NAME)
    project = ((cfg.get("projects") or {}).get(ROOT) or {}).get("mcpServers", {}).get(NAME)
    if not project:                              # the project key may lack/keep a trailing slash or space
        for k, v in (cfg.get("projects") or {}).items():
            if os.path.normpath(k) == os.path.normpath(ROOT):
                project = (v.get("mcpServers") or {}).get(NAME)
    return {"cli": bool(claude_cli()),
            "user": {"connected": bool(user), "url": (user or {}).get("url", "")},
            "project": {"connected": bool(project), "url": (project or {}).get("url", "")},
            "connected": bool(user or project), "current": reaches_this_cdn((user or {}).get("url", ""), port)}


def self_test(port):
    """MCP handshake + tools/list against this CDN, the way a client does it."""
    def call(payload, sid=""):
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if sid:
            h["Mcp-Session-Id"] = sid
        req = urllib.request.Request(f"http://127.0.0.1:{port}/mcp", data=json.dumps(payload).encode(), headers=h)
        with urllib.request.urlopen(req, timeout=10) as r:
            return json.loads(r.read().decode() or "{}"), r.headers.get("Mcp-Session-Id", sid)
    try:
        init, sid = call({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "NEXUS admin test", "version": "1"}}})
        if "error" in init:
            return {"ok": False, "message": init["error"].get("message", "refused")}
        tools, _ = call({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, sid)
        n = len((tools.get("result") or {}).get("tools", []))
        return {"ok": True, "message": f"Agent answers: {init['result']['serverInfo'].get('title', 'NEXUS')}, {n} tools"}
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "message": f"No answer from {endpoint(port)}: {e}"}


# ------------------------------------------------------------------ actions
def desktop_connect(port):
    cfg = _read_json(DESKTOP_CONFIG)
    if cfg is None:
        if not os.path.isdir(os.path.dirname(DESKTOP_CONFIG)):
            raise RuntimeError("Claude Desktop isn't installed on this Mac")
        cfg = {}
    else:
        shutil.copy2(DESKTOP_CONFIG, DESKTOP_CONFIG + ".nexus-backup")
    cfg.setdefault("mcpServers", {})[NAME] = {"command": python_path(), "args": [BRIDGE, endpoint(port)]}
    _write(DESKTOP_CONFIG, cfg)
    return "Added to Claude Desktop. Quit it (⌘Q) and reopen it to connect."


def desktop_disconnect():
    cfg = _read_json(DESKTOP_CONFIG)
    if not cfg or NAME not in (cfg.get("mcpServers") or {}):
        return "Claude Desktop had no NEXUS entry."
    shutil.copy2(DESKTOP_CONFIG, DESKTOP_CONFIG + ".nexus-backup")
    del cfg["mcpServers"][NAME]
    _write(DESKTOP_CONFIG, cfg)
    return "Removed from Claude Desktop. Quit it (⌘Q) and reopen it to apply."


def _write(path, cfg):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _claude(args):
    cli = claude_cli()
    if not cli:
        raise RuntimeError("the claude command wasn't found (install Claude Code or the Claude desktop app)")
    r = subprocess.run([cli] + args, capture_output=True, text=True, timeout=60, cwd=os.path.expanduser("~"))
    out = (r.stdout + r.stderr).strip()
    if r.returncode != 0:
        raise RuntimeError(out[-300:] or f"claude {' '.join(args)} failed")
    return out


def code_connect(port):
    st = code_status(port)
    if st["user"]["connected"]:
        if reaches_this_cdn(st["user"]["url"], port):
            return "Claude Code already has NEXUS for all sessions."
        _claude(["mcp", "remove", NAME, "--scope", "user"])
    _claude(["mcp", "add", "--scope", "user", "--transport", "http", NAME, endpoint(port)])
    return "Added to Claude Code for all sessions. New sessions connect automatically."


def code_disconnect():
    _claude(["mcp", "remove", NAME, "--scope", "user"])
    return "Removed from Claude Code (all-sessions setting). A project's own setting, if any, stays."
