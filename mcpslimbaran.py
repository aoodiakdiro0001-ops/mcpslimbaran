#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""mcpslimbaran - keep MCP tool schemas inside a token budget.

    mcpslimbaran audit --config ~/.claude.json --tools tools.json
    mcpslimbaran compact tools.json --out schema.slim.json
    mcpslimbaran profile create web-app --enable github,playwright --disable svelte
    mcpslimbaran slice --profile web-app --config .mcp.json --out .mcp.web.json
    mcpslimbaran gate --tools tools.json --baseline .cacheguard-lock.json --max-prefix-tokens 8000

Python 3.8+ standard library (tiktoken is used for exact counts when it is
installed locally; no network call is ever made).
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import budget  # noqa: E402
import prefix_hash  # noqa: E402
import probe  # noqa: E402
import slicer  # noqa: E402

VERSION = "1.0.0"


def collect_tools(args):
    tools = []
    if args.tools:
        tools.extend(probe.read_tools_json(args.tools))
    configs = probe.load_configs(args.config or None)
    if args.spawn:
        for entry in configs:
            tools.extend(probe.tools_from_server(entry["config"]))
    return tools, configs


def cmd_audit(args):
    tools, configs = collect_tools(args)
    if not tools:
        print("no tools found: pass --tools tools.json (exported by your client) or --spawn",
              file=sys.stderr)
        for entry in configs:
            print("  server %-24s %s" % (entry["name"], entry["source"]), file=sys.stderr)
        return 2
    result = budget.audit(tools, price_per_mtok=args.price)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    print("mcpslimbaran %s - MCP token budget" % VERSION)
    print("=" * 56)
    print("tools: %d · tokens: %d · $%.4f per turn · $%.2f per 1k turns" % (
        result["tools"], result["tokens"], result["cost_usd_per_turn"],
        result["cost_usd_per_1k_turns"]))
    print("prefix hash: " + prefix_hash.prefix_hash(tools))
    if result["over_limit"]:
        print("WARNING: %d tool(s) over the %d limit - clients may drop them silently"
              % (result["over_limit"], result["limit"]))
    print("%-32s %7s %8s" % ("TOOL", "TOKENS", "NOISE"))
    for item in result["per_tool"][:25]:
        print("%-32s %7d %7.1f%%" % (item["name"][:32], item["tokens"],
                                     item["bloat"]["pct_noise"]))
    if len(result["per_tool"]) > 25:
        print("... %d more" % (len(result["per_tool"]) - 25))
    return 0


def cmd_compact(args):
    with open(args.file, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    if isinstance(data, dict) and isinstance(data.get("tools"), list):
        before = data["tools"]
        after = slicer.compact_tools(before, args.drop_additional_properties)
        output = dict(data)
        output["tools"] = after
    elif isinstance(data, list):
        before = data
        after = slicer.compact_tools(before, args.drop_additional_properties)
        output = after
    else:
        before = [data]
        after = slicer.compact_schema(data, args.drop_additional_properties)
        output = after
    old_tokens = budget.estimate_tokens(json.dumps(before))
    new_tokens = budget.estimate_tokens(json.dumps(after))
    text = json.dumps(output, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
        print("wrote " + args.out, file=sys.stderr)
    else:
        sys.stdout.write(text)
    saved = 100.0 * (old_tokens - new_tokens) / old_tokens if old_tokens else 0.0
    print("tokens ~%d -> ~%d (-%.0f%%)" % (old_tokens, new_tokens, saved), file=sys.stderr)
    return 0


def cmd_profile_create(args):
    profile = slicer.save_profile(args.name, args.enable, args.disable, args.profiles)
    print("profile %s: enable=%s disable=%s" % (
        args.name, ",".join(profile["enable"]) or "-", ",".join(profile["disable"]) or "-"))
    return 0


def cmd_slice(args):
    profiles = slicer.load_profiles(args.profiles)
    profile = profiles.get(args.profile)
    if profile is None:
        print("unknown profile: " + args.profile, file=sys.stderr)
        return 2
    with open(args.config, "r", encoding="utf-8") as fh:
        config = json.load(fh)
    sliced = slicer.apply_profile(config, profile)
    text = json.dumps(sliced, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(text)
        print("wrote %s (%d server(s))" % (args.out, len(sliced["mcpServers"])))
    else:
        sys.stdout.write(text)
    return 0


def cmd_gate(args):
    try:
        tools = probe.read_tools_json(args.tools)
    except (OSError, ValueError) as error:
        print("cannot read tools: %s" % error, file=sys.stderr)
        return 2
    current = {
        "hash": prefix_hash.prefix_hash(tools),
        "tokens": sum(budget.tool_tokens(tool) for tool in tools),
        "tools": len(tools),
    }
    if args.update or not os.path.isfile(args.baseline):
        with open(args.baseline, "w", encoding="utf-8") as fh:
            json.dump(current, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        print("baseline written: %s (%d tools, %d tokens)" % (
            args.baseline, current["tools"], current["tokens"]))
        return 0
    with open(args.baseline, "r", encoding="utf-8") as fh:
        baseline = json.load(fh)
    problems = []
    if baseline.get("hash") != current["hash"]:
        problems.append("prefix hash changed (%s -> %s): the prompt cache will miss"
                        % (str(baseline.get("hash"))[:12], current["hash"][:12]))
    if args.max_prefix_tokens and current["tokens"] > args.max_prefix_tokens:
        problems.append("prefix tokens %d > %d" % (current["tokens"], args.max_prefix_tokens))
    if problems:
        for problem in problems:
            print("FAIL " + problem)
        return 1
    print("OK prefix unchanged (%d tools, %d tokens)" % (current["tools"], current["tokens"]))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="mcpslimbaran",
        description="MCP tool-schema token budget, prefix hash and per-project slicing.")
    parser.add_argument("--version", action="version", version="mcpslimbaran " + VERSION)
    sub = parser.add_subparsers(dest="command")

    audit = sub.add_parser("audit", help="token cost per tool, 256 limit, adapter noise")
    audit.add_argument("--config", action="append", default=[])
    audit.add_argument("--tools", default=None, help="tools/list JSON exported by the client")
    audit.add_argument("--spawn", action="store_true", help="ask each stdio server for tools/list")
    audit.add_argument("--price", type=float, default=budget.DEFAULT_PRICE_PER_MTOK)
    audit.add_argument("--json", action="store_true")

    compact = sub.add_parser("compact", help="remove adapter noise without breaking required/enum")
    compact.add_argument("file")
    compact.add_argument("--out", default=None)
    compact.add_argument("--drop-additional-properties", action="store_true")

    profile = sub.add_parser("profile", help="per-project server profiles")
    profile_sub = profile.add_subparsers(dest="profile_command")
    create = profile_sub.add_parser("create")
    create.add_argument("name")
    create.add_argument("--enable", action="append", default=[])
    create.add_argument("--disable", action="append", default=[])
    create.add_argument("--profiles", default=slicer.DEFAULT_PROFILES)
    create.set_defaults(func=cmd_profile_create)

    slice_cmd = sub.add_parser("slice", help="write a per-project .mcp.json")
    slice_cmd.add_argument("--profile", required=True)
    slice_cmd.add_argument("--config", required=True)
    slice_cmd.add_argument("--out", default=None)
    slice_cmd.add_argument("--profiles", default=slicer.DEFAULT_PROFILES)

    gate = sub.add_parser("gate", help="fail when the tools prefix changed or grew")
    gate.add_argument("--tools", required=True)
    gate.add_argument("--baseline", default=".cacheguard-lock.json")
    gate.add_argument("--max-prefix-tokens", type=int, default=None)
    gate.add_argument("--update", action="store_true")

    args = parser.parse_args(argv)
    if args.command == "audit":
        return cmd_audit(args)
    if args.command == "compact":
        return cmd_compact(args)
    if args.command == "profile":
        if getattr(args, "func", None):
            return args.func(args)
        parser.print_help()
        return 0
    if args.command == "slice":
        return cmd_slice(args)
    if args.command == "gate":
        return cmd_gate(args)
    parser.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
