# -*- coding: utf-8 -*-
"""Find MCP server configs and tool schemas (local only)."""
import json
import os
import subprocess

CONFIG_PATHS = (
    ".mcp.json",
    "mcp.json",
    "cline_mcp_settings.json",
    os.path.expanduser("~/.claude.json"),
    os.path.expanduser("~/.cursor/mcp.json"),
)


def load_configs(paths=None):
    """Every mcpServers entry from the given (or default) config files."""
    found = []
    for path in paths or CONFIG_PATHS:
        path = os.path.expanduser(path)
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8", errors="ignore") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            continue
        servers = data.get("mcpServers") or data.get("servers") or {}
        if isinstance(servers, dict):
            for name, config in servers.items():
                if isinstance(config, dict):
                    found.append({"source": path, "name": name, "config": config})
    return found


def read_tools_json(path):
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, list):
        return data
    return data.get("tools") or []


def tools_from_server(config, timeout=8):
    """Spawn a stdio server, do the initialize handshake, return tools/list.

    Best effort: an empty list means the server could not be probed, never
    that it has no tools. No shell is used.
    """
    command = config.get("command")
    args = [str(item) for item in (config.get("args") or [])]
    env = dict(os.environ)
    env.update({str(k): str(v) for k, v in (config.get("env") or {}).items()})
    if not command:
        return []
    try:
        proc = subprocess.Popen([command] + args, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                text=True, env=env)
    except OSError:
        return []

    import select
    import time

    def send(message):
        proc.stdin.write(json.dumps(message) + "\n")
        proc.stdin.flush()

    def read_until(wanted, deadline):
        while time.time() < deadline:
            ready, _, _ = select.select([proc.stdout], [], [],
                                       max(0.1, deadline - time.time()))
            if not ready:
                continue
            line = proc.stdout.readline()
            if not line:
                return None
            try:
                message = json.loads(line)
            except ValueError:
                continue
            if message.get("id") == wanted:
                return message
        return None

    tools = []
    try:
        send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "mcpslimbaran", "version": "1.0.0"}}})
        if read_until(1, time.time() + timeout) is None:
            return []
        send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        send({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        reply = read_until(2, time.time() + timeout)
        if reply and isinstance(reply.get("result"), dict):
            tools = reply["result"].get("tools") or []
    finally:
        try:
            proc.kill()
        except OSError:
            pass
    return tools
