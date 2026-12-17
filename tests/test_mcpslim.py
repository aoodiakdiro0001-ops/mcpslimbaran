# -*- coding: utf-8 -*-
"""Tests for mcpslimbaran - standard library only."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)

import budget  # noqa: E402
import mcpslimbaran as cli  # noqa: E402
import prefix_hash  # noqa: E402
import probe  # noqa: E402
import slicer  # noqa: E402


def quiet(function, *args):
    with contextlib.redirect_stdout(io.StringIO()), \
            contextlib.redirect_stderr(io.StringIO()):
        return function(*args)


def write(tmp, name, value):
    path = os.path.join(tmp, name)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(value, fh)
    return path


TOOL = {"name": "read_file", "description": "Read a file",
        "inputSchema": {"$schema": "https://json-schema.org/draft/2020-12/schema",
                        "title": "read_file", "type": "object",
                        "properties": {"path": {"type": "string", "title": "Path"}},
                        "required": ["path"], "additionalProperties": False}}


class BudgetTests(unittest.TestCase):
    def test_estimate_tokens_fallback(self):
        self.assertEqual(budget.estimate_tokens("abcd"), 1)
        self.assertEqual(budget.estimate_tokens("a" * 400), 100)
        self.assertEqual(budget.estimate_tokens(""), 1)

    def test_adapter_bloat(self):
        bloat = budget.adapter_bloat(TOOL)
        self.assertEqual(bloat["noise_keys"], ["$schema", "title"])
        self.assertGreater(bloat["bytes_noise"], 0)
        self.assertGreater(bloat["pct_noise"], 0)

    def test_audit_limit_and_cost(self):
        tools = [{"name": "t%d" % i, "inputSchema": {"type": "object"}} for i in range(300)]
        result = budget.audit(tools, price_per_mtok=3.0)
        self.assertEqual(result["tools"], 300)
        self.assertEqual(result["over_limit"], 44)
        self.assertGreater(result["tokens"], 0)
        self.assertGreater(result["cost_usd_per_turn"], 0)
        self.assertEqual(len(result["per_tool"]), 300)

    def test_audit_sorted_by_tokens(self):
        tools = [{"name": "small", "description": "x"},
                 {"name": "big", "description": "y" * 400}]
        result = budget.audit(tools)
        self.assertEqual(result["per_tool"][0]["name"], "big")


class PrefixHashTests(unittest.TestCase):
    def test_stable_and_order_sensitive(self):
        a = {"name": "a", "inputSchema": {"type": "object"}}
        b = {"name": "b", "inputSchema": {"type": "object"}}
        self.assertEqual(prefix_hash.prefix_hash([a, b]), prefix_hash.prefix_hash([a, b]))
        self.assertNotEqual(prefix_hash.prefix_hash([a, b]), prefix_hash.prefix_hash([b, a]))

    def test_one_byte_change(self):
        a = {"name": "a", "description": "read"}
        b = {"name": "a", "description": "read "}
        self.assertNotEqual(prefix_hash.prefix_hash([a]), prefix_hash.prefix_hash([b]))

    def test_diff(self):
        before = [{"name": "a"}, {"name": "b", "description": "old"}]
        after = [{"name": "a"}, {"name": "b", "description": "new"}, {"name": "c"}]
        result = prefix_hash.diff(before, after)
        self.assertEqual(result["added"], ["c"])
        self.assertEqual(result["changed"], ["b"])
        self.assertEqual(result["removed"], [])
        self.assertFalse(result["same"])


class SlicerTests(unittest.TestCase):
    def test_compact_keeps_required_and_enum(self):
        schema = {"$schema": "x", "title": "T", "type": "object",
                  "required": ["a"], "properties": {"a": {"type": "string",
                                                          "enum": ["x", "y"], "title": "A"}},
                  "additionalProperties": False}
        result = slicer.compact_schema(schema)
        self.assertNotIn("$schema", result)
        self.assertNotIn("title", result)
        self.assertEqual(result["required"], ["a"])
        self.assertEqual(result["properties"]["a"]["enum"], ["x", "y"])
        self.assertFalse(result["additionalProperties"])

    def test_compact_can_drop_additional_properties(self):
        self.assertNotIn("additionalProperties",
                         slicer.compact_schema(TOOL["inputSchema"], drop_additional=True))

    def test_compact_is_recursive(self):
        schema = {"type": "array", "items": {"title": "I", "type": "string"}}
        self.assertNotIn("title", slicer.compact_schema(schema)["items"])

    def test_profiles_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "profiles.json")
            slicer.save_profile("web", ["github", "playwright"], ["svelte"], path)
            profiles = slicer.load_profiles(path)
        self.assertEqual(profiles["web"]["enable"], ["github", "playwright"])
        self.assertEqual(profiles["web"]["disable"], ["svelte"])

    def test_apply_profile(self):
        config = {"mcpServers": {"github": {}, "playwright": {}, "svelte": {}}}
        sliced = slicer.apply_profile(config, {"enable": ["github", "playwright"],
                                               "disable": ["svelte"]})
        self.assertEqual(sorted(sliced["mcpServers"]), ["github", "playwright"])


class CliTests(unittest.TestCase):
    def test_probe_configs(self):
        with tempfile.TemporaryDirectory() as tmp:
            write(tmp, ".mcp.json", {"mcpServers": {"github": {"command": "npx"}}})
            found = probe.load_configs([os.path.join(tmp, ".mcp.json")])
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["name"], "github")

    def test_read_tools_json_shapes(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(len(probe.read_tools_json(write(tmp, "a.json", [TOOL]))), 1)
            self.assertEqual(len(probe.read_tools_json(
                write(tmp, "b.json", {"tools": [TOOL, TOOL]}))), 2)

    def test_audit_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = write(tmp, "tools.json", [TOOL])
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                code = cli.main(["audit", "--tools", path])
        self.assertEqual(code, 0)
        self.assertIn("tools: 1", buffer.getvalue())
        self.assertIn("prefix hash:", buffer.getvalue())

    def test_audit_without_tools_returns_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = quiet(cli.main, ["audit", "--config", os.path.join(tmp, "none.json")])
        self.assertEqual(code, 2)

    def test_compact_cli_writes_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = write(tmp, "tools.json", {"tools": [TOOL]})
            out = os.path.join(tmp, "slim.json")
            quiet(cli.main, ["compact", source, "--out", out])
            with open(out, encoding="utf-8") as fh:
                data = json.load(fh)
        self.assertNotIn("$schema", data["tools"][0]["inputSchema"])
        self.assertIn("required", data["tools"][0]["inputSchema"])

    def test_profile_and_slice_cli(self):
        with tempfile.TemporaryDirectory() as tmp:
            profiles = os.path.join(tmp, "profiles.json")
            config = write(tmp, "mcp.json", {"mcpServers": {"github": {}, "svelte": {}}})
            out = os.path.join(tmp, "mcp.web.json")
            quiet(cli.main, ["profile", "create", "web", "--enable", "github",
                             "--disable", "svelte", "--profiles", profiles])
            with contextlib.redirect_stdout(io.StringIO()):
                code = cli.main(["slice", "--profile", "web", "--config", config,
                                 "--out", out, "--profiles", profiles])
            with open(out, encoding="utf-8") as fh:
                sliced = json.load(fh)
        self.assertEqual(code, 0)
        self.assertEqual(list(sliced["mcpServers"]), ["github"])

    def test_gate_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            tools = write(tmp, "tools.json", [TOOL])
            baseline = os.path.join(tmp, "baseline.json")
            self.assertEqual(quiet(cli.main, ["gate", "--tools", tools,
                                              "--baseline", baseline]), 0)
            self.assertTrue(os.path.isfile(baseline))
            self.assertEqual(quiet(cli.main, ["gate", "--tools", tools,
                                              "--baseline", baseline]), 0)

            changed = write(tmp, "tools2.json", [TOOL, {"name": "extra"}])
            self.assertEqual(quiet(cli.main, ["gate", "--tools", changed,
                                              "--baseline", baseline]), 1)
            self.assertEqual(quiet(cli.main, ["gate", "--tools", changed,
                                              "--baseline", baseline, "--update"]), 0)
            self.assertEqual(quiet(cli.main, ["gate", "--tools", tools,
                                              "--baseline", baseline,
                                              "--max-prefix-tokens", "1"]), 1)

    def test_gate_needs_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = quiet(cli.main, ["gate", "--tools", os.path.join(tmp, "missing.json")])
        self.assertEqual(code, 2)


if __name__ == "__main__":
    import shutil  # noqa: F401  (kept for parity with the other suites)
    unittest.main()
