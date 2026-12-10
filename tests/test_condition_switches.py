"""Switched-off rules and groups behave as if they were not in the tree (everywhere)."""

from __future__ import annotations

import pandas as pd

from src.conditions import active_condition, is_on, parse_condition

TABLE = pd.DataFrame(
    {
        "symbol": ["A"] * 3,
        "date": ["2024-01-01", "2024-01-02", "2024-01-03"],
        "close": [10.0, 11.0, 12.0],
    }
)


def _compare(op: str, **extra) -> dict:
    """``close <op> 0`` as plain JSON, with optional enabled/note."""
    return {
        "type": "compare",
        "op": op,
        "left": {"type": "field", "name": "close"},
        "right": {"type": "number", "value": 0},
        **extra,
    }


def _group(children: list[dict], mode: str = "all", **extra) -> dict:
    return {"type": "group", "mode": mode, "children": children, **extra}


def test_is_on_is_false_only_for_enabled_false() -> None:
    on = parse_condition(_compare(">"))
    assert is_on(on)
    assert is_on(parse_condition(_compare(">", enabled=True)))
    assert not is_on(parse_condition(_compare(">", enabled=False)))
    assert is_on(parse_condition({"type": "number", "value": 1}))  # no enabled field at all


def test_disabled_child_is_removed() -> None:
    tree = parse_condition(_group([_compare(">"), _compare("<", enabled=False)]))
    assert active_condition(tree) == parse_condition(_group([_compare(">")]))


def test_a_tree_with_nothing_switched_off_comes_back_as_the_same_object() -> None:
    tree = parse_condition(_group([_compare(">"), _group([_compare(">")])]))
    assert active_condition(tree) is tree


def test_disabled_group_is_ignored_with_everything_inside_it() -> None:
    off_group = _group([_compare("<"), _compare(">")], enabled=False)  # an "on" child inside
    tree = parse_condition(_group([_compare(">"), off_group]))
    assert active_condition(tree) == parse_condition(_group([_compare(">")]))


def test_pruning_reaches_nested_groups_and_keeps_mode_label_and_note() -> None:
    inner = _group(
        [_compare(">"), _compare("<", enabled=False)], mode="any", label="Trend", note="why"
    )
    tree = parse_condition(_group([_compare(">"), inner], label="Top"))
    expected_inner = _group([_compare(">")], mode="any", label="Trend", note="why")
    assert active_condition(tree) == parse_condition(
        _group([_compare(">"), expected_inner], label="Top")
    )


def test_a_group_left_with_no_children_is_removed() -> None:
    emptied = _group([_compare("<", enabled=False)])
    tree = parse_condition(_group([_compare(">"), emptied]))
    assert active_condition(tree) == parse_condition(_group([_compare(">")]))
