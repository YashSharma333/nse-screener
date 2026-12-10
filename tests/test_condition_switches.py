"""Optional label, note and on/off fields on rules and groups."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from config import settings
from src.conditions.nodes import ConditionError, condition_to_dict, parse_condition

COMPARE = {
    "type": "compare",
    "op": ">",
    "left": {"type": "field", "name": "close", "days_ago": 0},
    "right": {"type": "number", "value": 1.0},
}


def test_new_fields_parse_and_round_trip() -> None:
    tree = {
        "type": "group",
        "mode": "all",
        "label": "Trend",
        "note": "core",
        "enabled": True,
        "children": [{**COMPARE, "enabled": False, "note": "x"}],
    }
    assert condition_to_dict(parse_condition(tree)) == tree


def test_library_files_dump_unchanged() -> None:
    """The new fields default to None and never appear in an existing dump."""
    paths = list(Path("strategies/library").glob("*.json"))
    assert paths
    for path in paths:
        raw = json.loads(path.read_text())["entry"]["condition"]
        assert condition_to_dict(parse_condition(raw)) == raw


@pytest.mark.parametrize("field", ["label", "note"])
def test_text_too_long_is_rejected(field: str) -> None:
    tree = {
        "type": "group",
        "mode": "all",
        field: "x" * (settings.CONDITION_TEXT_MAX + 1),
        "children": [COMPARE],
    }
    with pytest.raises(ConditionError):
        parse_condition(tree)


def test_text_at_the_limit_is_accepted() -> None:
    tree = {
        "type": "group",
        "mode": "all",
        "label": "x" * settings.CONDITION_TEXT_MAX,
        "children": [COMPARE],
    }
    assert condition_to_dict(parse_condition(tree)) == tree


def test_compare_has_no_label() -> None:
    with pytest.raises(ConditionError):
        parse_condition({**COMPARE, "label": "nope"})


def test_number_parts_still_reject_the_new_fields() -> None:
    for extra in ("enabled", "note", "label"):
        with pytest.raises(ConditionError):
            parse_condition({**COMPARE, "right": {"type": "number", "value": 1, extra: True}})
