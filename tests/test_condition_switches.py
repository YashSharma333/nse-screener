"""Optional label, note and on/off fields on rules and groups."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

from config import settings
from src.conditions.nodes import ConditionError, condition_to_dict, parse_condition
from src.conditions.scan import scan
from src.strategies.spec import StrategySpec
from tests.cache_helpers import write_cache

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


LIBRARY = sorted(Path("strategies/library").glob("*.json"))
NEW_KEYS = ("enabled", "note", "label")
# Its spec hash is pinned below, so it stays without labels.
UNLABELLED = "swing_momentum_2r.json"


def _keys(value: object) -> set[str]:
    """Every dict key anywhere inside a dumped tree."""
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _keys(v)}
    return set()


def test_library_strategies_serialize_without_the_new_keys() -> None:
    assert LIBRARY
    for path in LIBRARY:
        text = StrategySpec.from_json(path).to_json()
        # A library file may carry group labels (display only); nothing else is new.
        for key in NEW_KEYS if path.name == UNLABELLED else ("enabled", "note"):
            assert f'"{key}"' not in text, (path, key)


def test_plain_dump_hides_unset_fields() -> None:
    group = parse_condition({"type": "group", "mode": "all", "children": [COMPARE]})
    assert not _keys(group.model_dump(mode="json")) & set(NEW_KEYS)
    assert not _keys(json.loads(group.model_dump_json())) & set(NEW_KEYS)


def test_set_fields_show_in_dumps_and_change_the_hash() -> None:
    base = json.loads(LIBRARY[0].read_text())
    plain = StrategySpec.from_json(dict(base))
    tree = base["entry"]["condition"]
    switched = {**base, "entry": {**base["entry"], "condition": {**tree}}}
    node = switched["entry"]["condition"]
    if node["type"] == "group":
        node["label"] = "x"
    else:
        node["enabled"] = False
    spec = StrategySpec.from_json(switched)
    assert _keys(spec.model_dump(mode="json")) & set(NEW_KEYS)
    assert spec.spec_hash != plain.spec_hash


def test_group_label_and_compare_enabled_dump_when_set() -> None:
    group = parse_condition(
        {"type": "group", "mode": "all", "label": "x", "children": [{**COMPARE, "enabled": False}]}
    )
    dumped = group.model_dump(mode="json")
    assert dumped["label"] == "x"
    assert dumped["children"][0]["enabled"] is False
    assert "note" not in dumped


def test_library_hash_is_pinned() -> None:
    """Pins "old files keep byte-identical hashes" (value from the commit before the new fields)."""
    spec = StrategySpec.from_json(Path("strategies/library/swing_momentum_2r.json"))
    assert spec.spec_hash == "38dd80d19b44088872405057bd22176234b52af031f3988fcd6416f0798f4df4"


def _compare(value: float, **extra: object) -> dict:
    """A ``close > value`` rule."""
    return {
        "type": "compare",
        "op": ">",
        "left": {"type": "field", "name": "close", "days_ago": 0},
        "right": {"type": "number", "value": value},
        **extra,
    }


def test_true_false_paths_order() -> None:
    from src.conditions.paths import true_false_paths

    tree = parse_condition(
        {
            "type": "group",
            "mode": "all",
            "children": [
                _compare(1),
                {
                    "type": "group",
                    "mode": "all",
                    "children": [_compare(2, enabled=False), _compare(3)],
                },
            ],
        }
    )

    assert [path for path, _part in true_false_paths(tree)] == ["", "0", "1", "1.0", "1.1"]
    assert true_false_paths(tree)[0][1] is tree


def test_describe_label_and_off() -> None:
    from src.conditions.describe import describe, describe_line

    group = parse_condition(
        {"type": "group", "mode": "all", "label": "Trend", "children": [_compare(1), _compare(2)]}
    )
    off = parse_condition(_compare(1, enabled=False))
    plain = parse_condition({"type": "group", "mode": "any", "children": [_compare(1)]})

    assert describe_line(group) == "Trend: all of 2 parts"
    assert describe_line(off) == "close > 1 (off)"
    assert describe(plain) == "any 1 of 1 parts"
    assert describe_line(plain) == "any 1 of 1 parts"


DAY = date(2025, 1, 3)


@pytest.fixture
def counts_cache() -> None:
    """Seven stocks over three days: 4 EQ (two close at 150, two at 50) and 3 SM (all at 50).

    One EQ stock has no row on the last day, so it must not be counted for that day.
    """
    prices = {"A": 150, "B": 150, "C": 50, "D": 50, "X": 50, "Y": 50, "Z": 50}
    rows = []
    for symbol, close in prices.items():
        for day in [date(2025, 1, 1), date(2025, 1, 2), DAY]:
            rows.append(
                {
                    "symbol": symbol,
                    "date": day,
                    "series": "EQ" if symbol in "ABCD" else "SM",
                    "open": close,
                    "high": close,
                    "low": close,
                    "close": close,
                    "volume": 1000.0,
                    "market_cap": 1e10,
                }
            )
    frame = pd.DataFrame(rows)
    # Stock "E" trades only before the scan day: it must not appear in the counts.
    gone = frame[frame["symbol"] == "D"].assign(symbol="E", date=date(2025, 1, 2))
    write_cache(pd.concat([frame, gone.head(1)], ignore_index=True))


def test_series_stocks(counts_cache) -> None:
    condition = parse_condition(_compare(100))

    counted = scan(condition, on_day=DAY, with_counts=True)

    assert counted.series_stocks == {"EQ": 4, "SM": 3}
    assert scan(condition, on_day=DAY).series_stocks == {}
    assert scan(condition, on_day=DAY).part_counts == {}


def test_part_counts_by_series(counts_cache) -> None:
    condition = parse_condition(
        {"type": "group", "mode": "all", "children": [_compare(100), _compare(10)]}
    )

    result = scan(condition, on_day=DAY, with_counts=True)

    # Each part counts on its own; every series on the day shows up, also with 0.
    assert result.part_counts["0"] == {"EQ": 2, "SM": 0}
    assert result.part_counts["1"] == {"EQ": 4, "SM": 3}
    assert result.part_counts[""] == {"EQ": 2, "SM": 0}
    assert len(result.rows) == 2


def test_part_counts_skip_disabled(counts_cache) -> None:
    condition = parse_condition(
        {
            "type": "group",
            "mode": "all",
            "children": [
                _compare(100),
                {
                    "type": "group",
                    "mode": "any",
                    "children": [_compare(1, enabled=False), _compare(60), _compare(10)],
                },
                {"type": "group", "mode": "all", "enabled": False, "children": [_compare(1)]},
            ],
        }
    )

    result = scan(condition, on_day=DAY, with_counts=True)

    assert set(result.part_counts) == {"", "0", "1", "1.1", "1.2"}
    assert result.part_counts["1.1"] == {"EQ": 2, "SM": 0}
    # A group counts with its off child dropped: "any of 60 / 10" leaves every stock true.
    assert result.part_counts["1"] == {"EQ": 4, "SM": 3}


def test_a_group_with_every_child_off_is_left_out_not_a_crash(counts_cache) -> None:
    condition = parse_condition(
        {
            "type": "group",
            "mode": "all",
            "children": [
                _compare(100),
                {"type": "group", "mode": "all", "children": [_compare(1, enabled=False)]},
            ],
        }
    )

    result = scan(condition, on_day=DAY, with_counts=True)

    assert set(result.part_counts) == {"", "0"}
    assert result.part_counts["0"] == {"EQ": 2, "SM": 0}


def test_counts_cost_no_extra_batches(counts_cache, monkeypatch: pytest.MonkeyPatch) -> None:
    from src.computation import cache_reader

    calls: list[int] = []
    original = cache_reader.iter_stock_batches

    def counting(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setattr(cache_reader, "iter_stock_batches", counting)
    condition = parse_condition(
        {"type": "group", "mode": "all", "children": [_compare(100), _compare(10)]}
    )

    scan(condition, on_day=DAY)
    scan(condition, on_day=DAY, with_counts=True)

    assert len(calls) == 2  # one streaming pass per scan, with or without the counts


def test_active_parts_gives_each_part_with_its_pruned_form_or_none() -> None:
    from src.conditions.paths import active_parts

    tree = parse_condition(
        {
            "type": "group",
            "mode": "all",
            "children": [
                _compare(1),
                {
                    "type": "group",
                    "mode": "all",
                    "enabled": False,
                    "children": [_compare(2), _compare(3)],
                },
                {
                    "type": "group",
                    "mode": "all",
                    "children": [_compare(4, enabled=False)],
                },
            ],
        }
    )

    found = {path: active is not None for path, _part, active in active_parts(tree)}

    # "1" is off; "1.0"/"1.1" have an off parent; "2" is on but nothing is left in it
    assert found == {
        "": True,
        "0": True,
        "1": False,
        "1.0": False,
        "1.1": False,
        "2": False,
        "2.0": False,
    }
