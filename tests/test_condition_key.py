"""condition_key: the cache key of a condition tree (labels and notes do not change it)."""

from __future__ import annotations

from typing import Any

from src.conditions import parse_condition
from src.conditions.key import condition_key


def _tree(label: str | None = None, note: str | None = None, value: float = 5) -> dict[str, Any]:
    compare: dict[str, Any] = {
        "type": "compare",
        "op": ">",
        "left": {"type": "field", "name": "close"},
        "right": {"type": "number", "value": value},
    }
    if note is not None:
        compare["note"] = note
    group: dict[str, Any] = {"type": "group", "mode": "all", "children": [compare]}
    if label is not None:
        group["label"] = label
    return group


def test_label_and_note_do_not_change_the_key() -> None:
    plain = condition_key(parse_condition(_tree()))
    assert condition_key(parse_condition(_tree(label="A", note="n"))) == plain


def test_a_changed_rule_or_switch_changes_the_key() -> None:
    plain = condition_key(parse_condition(_tree()))
    assert condition_key(parse_condition(_tree(value=6))) != plain
    off = _tree()
    off["children"][0]["enabled"] = False
    assert condition_key(parse_condition(off)) != plain


def test_key_is_the_same_for_the_same_tree() -> None:
    assert condition_key(parse_condition(_tree())) == condition_key(parse_condition(_tree()))
