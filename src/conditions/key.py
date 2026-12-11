"""The cache key of a condition (shared by the scanner page and the API; no UI imports)."""

from __future__ import annotations

import json
from typing import Any

from src.conditions.nodes import Node, condition_to_dict

# Text that never changes a result. ``enabled`` is NOT here: a switch changes what is scanned
# and which paths get counts.
_TEXT_ONLY = ("label", "note")


def _strip_text(data: Any) -> Any:
    """``data`` (a dumped tree) without ``label`` and ``note`` at any depth."""
    if isinstance(data, dict):
        return {k: _strip_text(v) for k, v in data.items() if k not in _TEXT_ONLY}
    if isinstance(data, list):
        return [_strip_text(item) for item in data]
    return data


def condition_key(condition: Node) -> str:
    """The condition as sorted JSON text, without labels and notes.

    The key is built from the ORIGINAL tree, not the pruned one: ``part_counts`` is keyed by
    paths of the original tree, so two trees that prune to the same rules but sit differently
    must not share a result. Only ``label`` and ``note`` are dropped (they change no number),
    so editing a label or note is a cache hit while any rule or switch change is a new key.
    """
    return json.dumps(_strip_text(condition_to_dict(condition)), sort_keys=True)
