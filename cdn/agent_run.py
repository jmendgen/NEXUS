"""Run the NEXUS recommendation agent from the admin page (Agents tab → Run now).

Starts Claude Code headless (`claude -p`) with one of the MCP server's prompts
(refresh_recommendations or daily_refresh). The run is locked down:

* --tools ""                      no built-in tools: no shell, no file access, no web
* --mcp-config + --strict-mcp-config   only the NEXUS MCP server of this CDN
* --allowedTools mcp__nexus       its tools run without asking (anything else is refused)

so all the agent can do is read viewers / the catalogue / the guides and publish rows, picks and the
Home announcement, exactly as when you ask Claude yourself. It uses the Claude account signed in to
Claude Code / the Claude app on this Mac. One run at a time; the result shows on the Agents tab.
"""
import json
import os
import subprocess
import threading
import time

import agent_connect

TIMEOUT = 600
_lock = threading.Lock()
_job = {"state": "idle"}


def status():
    with _lock:
        j = dict(_job)
    if j.get("state") == "running":
        j["elapsed"] = int(time.time() - j["started"])
    return j


TOKEN_FILE = os.path.expanduser("~/.config/nexus/claude-oauth-token")


def _env():
    """Environment for the headless run. Drops the Claude desktop session variables the CDN may have
    inherited (they make the CLI expect the desktop app to sign it in), and, if the user created
    TOKEN_FILE (from `claude setup-token`), passes that token so the run is signed in. The token is only
    read here and handed to Claude Code; it is never logged or shown."""
    env = {k: v for k, v in os.environ.items()
           if not k.startswith(("CLAUDE_", "CLAUDECODE")) and k not in ("ANTHROPIC_BASE_URL",)}
    try:
        tok = open(TOKEN_FILE, encoding="utf-8").read().strip()
        if tok:
            env["CLAUDE_CODE_OAUTH_TOKEN"] = tok
    except OSError:
        pass
    return env


def start(prompt_name, prompt_text, port):
    cli = agent_connect.claude_cli()
    if not cli:
        raise RuntimeError("the claude command wasn't found (install Claude Code or the Claude desktop app)")
    with _lock:
        if _job.get("state") == "running":
            raise RuntimeError("an agent run is already in progress")
        _job.clear()
        _job.update({"state": "running", "prompt": prompt_name, "started": time.time()})
    mcp = json.dumps({"mcpServers": {"nexus": {"type": "http", "url": f"http://localhost:{port}/mcp"}}})
    cmd = [cli, "-p", prompt_text, "--output-format", "json", "--tools", "",
           "--mcp-config", mcp, "--strict-mcp-config", "--allowedTools", "mcp__nexus"]

    def run():
        out = {"state": "error"}
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT, env=_env(),
                               cwd=agent_connect.HERE, stdin=subprocess.DEVNULL)
            try:
                res = json.loads(r.stdout.strip().splitlines()[-1])
            except (ValueError, IndexError):
                res = {}
            text = res.get("result") or (r.stderr or r.stdout).strip()[-600:]
            ok = r.returncode == 0 and not res.get("is_error")
            if not ok and ("not logged in" in text.lower() or "/login" in text):
                text = ("Claude Code isn't signed in for runs started by the CDN (one-time step). In Terminal run:\n"
                        f'"{cli}" setup-token\n'
                        "sign in in the browser, then save the token it prints (only you handle it):\n"
                        "mkdir -p ~/.config/nexus && pbpaste > ~/.config/nexus/claude-oauth-token && "
                        "chmod 600 ~/.config/nexus/claude-oauth-token\n"
                        "(copy the token first), then press the button again.")
            out = {"state": "done" if ok else "error", "result": text[:2000],
                   "turns": res.get("num_turns"), "costUsd": res.get("total_cost_usd")}
        except subprocess.TimeoutExpired:
            out = {"state": "error", "result": f"stopped after {TIMEOUT // 60} minutes"}
        except Exception as e:  # noqa: BLE001
            out = {"state": "error", "result": str(e)}
        with _lock:
            _job.update(out, finished=time.time(), seconds=int(time.time() - _job["started"]))
        print(f"[agents] run {prompt_name}: {out['state']} in {_job['seconds']} s", flush=True)

    threading.Thread(target=run, name="agent-run", daemon=True).start()
    return status()
