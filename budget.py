# -*- coding: utf-8 -*-
"""Token cost of MCP tool schemas and the 256-tool limit."""
import json

DEFAULT_PRICE_PER_MTOK = 3.0  # USD per million input tokens (edit with --price)
DEFAULT_TOOL_LIMIT = 256
NOISE_KEYS = ("$schema", "title")


def estimate_tokens(text):
    """Exact with tiktoken when installed, otherwise ~4 characters per token."""
    try:
        import tiktoken  # optional, local BPE, no API
        return len(tiktoken.get_encoding("cl100k_base").encode(text))
    except Exception:
        return max(1, round(len(text) / 4))


def tool_tokens(tool):
    return estimate_tokens(json.dumps(tool, ensure_ascii=False, sort_keys=True))


def adapter_bloat(tool):
    """How many bytes the adapter noise ($schema, title) adds to one schema."""
    schema = tool.get("inputSchema") or tool.get("input_schema") or {}
    text = json.dumps(schema, ensure_ascii=False, sort_keys=True)
    noise = {key: schema[key] for key in NOISE_KEYS if key in schema}
    noise_bytes = len(json.dumps(noise, ensure_ascii=False, sort_keys=True)) if noise else 0
    return {
        "noise_keys": sorted(noise),
        "bytes_total": len(text),
        "bytes_noise": noise_bytes,
        "pct_noise": round(noise_bytes * 100.0 / len(text), 1) if text else 0.0,
    }


def audit(tools, price_per_mtok=DEFAULT_PRICE_PER_MTOK, limit=DEFAULT_TOOL_LIMIT):
    per_tool = []
    for tool in tools:
        per_tool.append({
            "name": tool.get("name", "?"),
            "tokens": tool_tokens(tool),
            "bloat": adapter_bloat(tool),
        })
    total = sum(item["tokens"] for item in per_tool)
    return {
        "tools": len(tools),
        "tokens": total,
        "cost_usd_per_turn": round(total / 1e6 * price_per_mtok, 4),
        "cost_usd_per_1k_turns": round(total * 1000 / 1e6 * price_per_mtok, 2),
        "limit": limit,
        "over_limit": max(0, len(tools) - limit),
        "noise_bytes": sum(item["bloat"]["bytes_noise"] for item in per_tool),
        "per_tool": sorted(per_tool, key=lambda item: (-item["tokens"], item["name"])),
    }
