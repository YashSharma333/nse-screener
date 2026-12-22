"""active_condition: switched-off rules and groups behave as if they were not in the tree."""

from __future__ import annotations

import pandas as pd
import pytest

from src.conditions import (
    ConditionError,
    active_condition,
    evaluate,
    evaluate_number,
    is_on,
    parse_condition,
)
from src.conditions.scan import rows_needed_for

TABLE = pd.DataFrame(
    {
        "symbol": ["A"] * 3,
        "date": ["2024-01-01", "2024-01-02", "2024-01-03"],
        "close": [10.0, 11.0, 12.0],
    }
)

TABLE5 = pd.DataFrame(
    {
        "symbol": ["A"] * 8,
        "date": [f"2024-01-0{day}" for day in range(1, 9)],
        "close": [10.0 + day for day in range(8)],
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


def test_every_rule_off_raises() -> None:
    all_off = parse_condition(_group([_compare(">", enabled=False)]))
    with pytest.raises(ConditionError, match="Every rule is switched off"):
        active_condition(all_off)
    with pytest.raises(ConditionError, match="Every rule is switched off"):
        active_condition(parse_condition(_compare(">", enabled=False)))  # an off root
    nested = parse_condition(_group([_group([_compare(">", enabled=False)])]))
    with pytest.raises(ConditionError, match="Every rule is switched off"):
        active_condition(nested)


def test_any_2_with_one_left_raises() -> None:
    tree = parse_condition(
        _group([_compare(">"), _compare("<", enabled=False), _compare(">=")], mode="any_2")
    )
    assert len(active_condition(tree).children) == 2  # two left is still fine
    tree = parse_condition(
        _group(
            [_compare(">"), _compare("<", enabled=False), _compare(">=", enabled=False)],
            mode="any_2",
        )
    )
    with pytest.raises(ConditionError, match="at least 2") as caught:
        active_condition(tree)
    assert str(caught.value).startswith("Group root: ")


def test_the_error_names_the_group_by_its_place_in_the_original_tree() -> None:
    squeezed = _group([_compare(">"), _compare("<", enabled=False)], mode="any_2")
    # the first child is a group that is switched off entirely: indexes still count it
    first = _group([_compare(">")], enabled=False)
    deep = parse_condition(_group([first, _group([_compare(">"), squeezed])]))
    with pytest.raises(ConditionError, match=r"^Group 1\.1: .*at least 2"):
        active_condition(deep)


def test_disabled_child_is_ignored_by_evaluate() -> None:
    tree = parse_condition(_group([_compare(">"), _compare("<", enabled=False)]))
    assert evaluate(tree, TABLE).all()
    without_switch = parse_condition(_group([_compare(">"), _compare("<")]))
    assert not evaluate(without_switch, TABLE).any()


def test_pruning_preserves_negate() -> None:
    tree = parse_condition(
        {**_group([_compare(">"), _compare("<", enabled=False)]), "negate": True}
    )
    pruned = active_condition(tree)
    assert pruned.negate is True
    assert not evaluate(tree, TABLE).any()


def test_disabled_group_is_ignored_by_evaluate() -> None:
    off_group = _group([_compare("<")], enabled=False)  # would be false on every row
    tree = parse_condition(_group([_compare(">"), off_group]))
    assert evaluate(tree, TABLE).all()


def test_evaluate_of_a_tree_with_every_rule_off_raises() -> None:
    tree = parse_condition(_group([_compare(">", enabled=False)]))
    with pytest.raises(ConditionError, match="Every rule is switched off"):
        evaluate(tree, TABLE)


def test_rows_needed_ignores_disabled() -> None:
    off_sma = {
        "type": "compare",
        "op": ">",
        "left": {"type": "field", "name": "close"},
        "right": {"type": "indicator", "name": "sma", "params": {"length": 200}},
        "enabled": False,
    }
    tree = parse_condition(_group([_compare(">"), off_sma]))
    assert rows_needed_for([tree]) > 1  # the plain tree still reads 200 rows
    assert rows_needed_for([active_condition(tree)]) == 1


def _count_window(source: dict, length: int = 5) -> dict:
    return {"type": "window", "stat": "count", "length": length, "source": source}


def _count_at_least(source: dict, minimum: int = 3, **extra) -> dict:
    return {
        "type": "compare",
        "op": ">=",
        "left": _count_window(source),
        "right": {"type": "number", "value": minimum},
        **extra,
    }


def test_a_switched_off_rule_inside_a_count_source_is_ignored() -> None:
    inner = _group([_compare(">"), _compare("<", enabled=False)])
    tree = parse_condition(_group([_count_at_least(inner), _compare(">")]))
    # inner is close>0 only: the count over 5 days is 5 on every row from the 5th day on
    assert evaluate(tree, TABLE5).iloc[4:].all()
    expected = parse_condition(_group([_count_at_least(_group([_compare(">")])), _compare(">")]))
    assert active_condition(tree) == expected


def test_a_switched_off_sma_inside_a_count_source_is_not_counted_in_rows_needed() -> None:
    off_sma = {
        "type": "compare",
        "op": ">",
        "left": {"type": "field", "name": "close"},
        "right": {"type": "indicator", "name": "sma", "params": {"length": 200}},
        "enabled": False,
    }
    tree = parse_condition(_group([_count_at_least(_group([_compare(">"), off_sma]))]))
    assert rows_needed_for([active_condition(tree)]) == 5


def test_evaluate_number_skips_switched_off_rules_in_a_count_window() -> None:
    inner = _group([_compare(">"), _compare("<", enabled=False)])
    window = parse_condition(_count_window(inner))
    assert evaluate_number(window, TABLE5).iloc[4:].eq(5).all()


def test_a_group_emptied_inside_a_count_source_raises() -> None:
    inner = _group([_compare("<", enabled=False)])
    tree = parse_condition(_group([_count_at_least(inner)]))
    with pytest.raises(ConditionError, match="Every rule is switched off in a count filter"):
        active_condition(tree)


def test_a_switched_off_compare_as_the_window_source_itself_is_ignored() -> None:
    tree = parse_condition(_count_at_least(_compare(">", enabled=True)))
    off_source = parse_condition(_count_at_least(_compare(">", enabled=False)))
    assert active_condition(off_source) is off_source  # the switch means nothing there
    assert evaluate(off_source, TABLE5).equals(evaluate(tree, TABLE5))


def test_a_number_root_is_pruned_and_never_raises_for_being_off() -> None:
    plain = parse_condition({"type": "field", "name": "close"})
    assert active_condition(plain) is plain
