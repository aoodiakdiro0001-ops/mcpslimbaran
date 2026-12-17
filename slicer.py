# -*- coding: utf-8 -*-
"""Per-project MCP profiles and lossless schema compaction."""
import json
import os

NOISE_KEYS = ("$schema", "title")
DEFAULT_PROFILES = os.path.join(".mcpslim", "profiles.json")


def compact_schema(schema, drop_additional=False):
    """Drop adapter noise recursively; never touch required, enum or properties names."""
    if isinstance(schema, list):
        return [compact_schema(item, drop_additional) for item in schema]
    if not isinstance(schema, dict):
        return schema
    result = {}
    for key, value in schema.items():
        if key in NOISE_KEYS:
            continue
        if key == "additionalProperties" and drop_additional:
            continue
        if key in ("properties", "$defs", "definitions", "patternProperties") and isinstance(value, dict):
            result[key] = {name: compact_schema(sub, drop_additional)
                           for name, sub in value.items()}
        else:
            result[key] = compact_schema(value, drop_additional)
    return result


def compact_tools(tools, drop_additional=False):
    compacted = []
    for tool in tools:
        copy = dict(tool)
        for field in ("inputSchema", "input_schema"):
            if isinstance(copy.get(field), dict):
                copy[field] = compact_schema(copy[field], drop_additional)
        compacted.append(copy)
    return compacted


def load_profiles(path=DEFAULT_PROFILES):
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_profile(name, enable=None, disable=None, path=DEFAULT_PROFILES):
    profiles = load_profiles(path)
    profiles[name] = {"enable": enable or [], "disable": disable or []}
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(profiles, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    return profiles[name]


def apply_profile(config, profile):
    """Keep only the servers a profile enables and none it disables."""
    servers = config.get("mcpServers") or config.get("servers") or {}
    enable = set(profile.get("enable") or [])
    disable = set(profile.get("disable") or [])
    kept = {name: value for name, value in servers.items()
            if (not enable or name in enable) and name not in disable}
    result = dict(config)
    result.pop("servers", None)
    result["mcpServers"] = kept
    return result
