# -*- coding: utf-8 -*-
"""Prefix fingerprint: detect a one-byte change that breaks the prompt cache."""
import hashlib
import json


def canonical(tools):
    """Stable bytes for the tools block: object keys sorted, array order kept.

    The array order is deliberately preserved: the model sees the tools in the
    order they are sent, so a reordered list is a different prefix even when
    the set is the same.
    """
    return json.dumps(tools, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def prefix_hash(tools):
    return hashlib.sha256(canonical(tools).encode("utf-8")).hexdigest()


def diff(before, after):
    """Named tools added, removed or changed between two snapshots."""
    def index(items):
        return {item.get("name", "?"): json.dumps(item, sort_keys=True, ensure_ascii=False)
                for item in items}

    old, new = index(before), index(after)
    return {
        "added": sorted(set(new) - set(old)),
        "removed": sorted(set(old) - set(new)),
        "changed": sorted(name for name in set(old) & set(new) if old[name] != new[name]),
        "same": prefix_hash(before) == prefix_hash(after),
    }
