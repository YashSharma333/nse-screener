"""The batch-streamed scan engine (src/conditions/scan.py, cache_reader.iter_stock_batches).

The rule these tests protect: evaluating a condition one batch of whole stocks at a time gives
exactly the same answer as evaluating one table of every stock, for any indicator and any
numbers, while only one batch is ever held in memory.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from config import settings
from src.computation import cache_reader
from src.computation.indicators.resolver import ind
from src.conditions import evaluate, parse_condition
from src.conditions.describe import describe, iter_parts, top_level_parts, uses_index
from src.conditions.scan import ScanTimeLimitError, explain, explain_tree, scan, value_parts

SYMBOLS = ["AAA", "BBB", "CCC", "DDD", "EEE", "FFF"]
DAYS = list(pd.bdate_range("2025-01-01", periods=80).date)

# EMA vs SMA, a nested indicator, "N days ago", a window and an index part: every kind of
# look-back the engine has.
CONDITION = parse_condition(
    {
        "type": "group",
        "mode": "all",
        "children": [
            {
                "type": "compare",
                "op": ">",
                "left": {"type": "indicator", "name": "ema", "params": {"length": 12}},
                "right": {"type": "indicator", "name": "sma", "params": {"length": 26}},
            },
            {
                "type": "compare",
                "op": ">",
                "left": {
                    "type": "indicator",
                    "name": "sma",
                    "params": {"length": 5},
                    "source": {"type": "indicator", "name": "rsi", "params": {"length": 9}},
                },
                "right": {"type": "number", "value": 40},
            },
            {
                "type": "compare",
                "op": ">=",
                "left": {"type": "field", "name": "close"},
                "right": {
                    "type": "math",
                    "op": "*",
                    "left": {"type": "number", "value": 0.9},
                    "right": {
                        "type": "window",
                        "stat": "max",
                        "length": 20,
                        "source": {"type": "field", "name": "high"},
                        "days_ago": 1,
                    },
                },
            },
            {
                "type": "compare",
                "op": ">",
                "left": {"type": "field", "name": "close", "days_ago": 3},
                "right": {
                    "type": "math",
                    "op": "*",
                    "left": {"type": "index", "index": "NIFTY 500"},
                    "right": {"type": "number", "value": 0.001},
                },
            },
        ],
    }
)


def _prices() -> pd.DataFrame:
    """Seeded random walks for six stocks (some trend up, some down)."""
    rng = np.random.default_rng(7)
    frames = []
    for number, symbol in enumerate(SYMBOLS):
        drift = 0.4 if number % 2 == 0 else -0.2
        close = 100 + np.cumsum(rng.normal(drift, 1.5, len(DAYS)))
        frames.append(
            pd.DataFrame(
                {
                    "symbol": symbol,
                    "date": DAYS,
                    "series": "EQ" if number < 4 else "SM",
                    "open": close,
                    "high": close + 1.0,
                    "low": close - 1.0,
                    "close": close,
                    "volume": 1000.0 + number,
                    "market_cap": 1e10 * (number + 1),
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


def _benchmarks() -> pd.DataFrame:
    return pd.DataFrame(
        {"index_code": "NIFTY 500", "date": DAYS, "close": np.linspace(20000, 22000, len(DAYS))}
    )


def _write(path: Path, prices: pd.DataFrame, row_group_rows: int) -> None:
    """Write ``prices`` with small row groups (so stocks are split across them on purpose)."""
    table = pa.Table.from_pandas(prices, preserve_index=False)
    table = table.set_column(
        table.schema.get_field_index("date"), "date", pa.array(prices["date"], pa.date32())
    )
    pq.write_table(table, path, row_group_size=row_group_rows)
    path.with_suffix(".meta.json").write_text(json.dumps({"db_max_date": str(DAYS[-1])}))


@pytest.fixture
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> pd.DataFrame:
    """A cache whose row groups (60 rows) cut through stocks (80 days each)."""
    prices = _prices()
    path = tmp_path / "indicators.parquet"
    _write(path, prices, row_group_rows=60)
    _benchmarks().to_parquet(tmp_path / "benchmarks.parquet", index=False)
    monkeypatch.setattr(settings, "INDICATORS_CACHE_PATH", path)
    monkeypatch.setattr(settings, "BENCHMARKS_CACHE_PATH", tmp_path / "benchmarks.parquet")
    # One row group per batch, so the batches really cut through the stocks' row groups.
    monkeypatch.setattr(settings, "CACHE_BATCH_ROWS", 1)
    return prices


# ---------------------------------------------------------------------------
# iter_stock_batches
# ---------------------------------------------------------------------------
def test_every_batch_holds_whole_stocks_even_when_row_groups_split_them(cache) -> None:
    batches = list(cache_reader.iter_stock_batches(columns=["close"]))

    seen = [symbol for batch in batches for symbol in batch["symbol"].unique()]
    assert sorted(seen) == SYMBOLS  # every stock exactly once
    for batch in batches:
        assert (batch.groupby("symbol").size() == len(DAYS)).all()  # whole history
        assert list(batch.columns) == ["symbol", "date", "close"]


def test_batches_are_sorted_by_stock_then_day(cache) -> None:
    for batch in cache_reader.iter_stock_batches(columns=["close"]):
        ordered = batch.sort_values(["symbol", "date"], kind="stable").reset_index(drop=True)
        pd.testing.assert_frame_equal(batch, ordered)


def test_asking_for_one_stock_reads_only_the_row_groups_that_can_hold_it(
    cache, monkeypatch: pytest.MonkeyPatch
) -> None:
    read: list[int] = []
    original = pq.ParquetFile.read_row_group

    def counting(self, index, *args, **kwargs):
        read.append(index)
        return original(self, index, *args, **kwargs)

    monkeypatch.setattr(pq.ParquetFile, "read_row_group", counting)

    batches = list(cache_reader.iter_stock_batches(columns=["close"], symbols=["CCC"]))

    total_groups = pq.ParquetFile(settings.INDICATORS_CACHE_PATH).metadata.num_row_groups
    assert pd.concat(batches)["symbol"].unique().tolist() == ["CCC"]
    assert len(pd.concat(batches)) == len(DAYS)
    assert 0 < len(read) < total_groups


def test_no_cache_gives_no_batches() -> None:
    assert list(cache_reader.iter_stock_batches()) == []
    assert cache_reader.latest_day() is None
    assert cache_reader.saved_columns() == []


# ---------------------------------------------------------------------------
# scan == evaluate on one big table
# ---------------------------------------------------------------------------
def test_streamed_scan_equals_one_table_of_every_stock(cache) -> None:
    whole = cache.sort_values(["symbol", "date"]).reset_index(drop=True)
    expected = whole[evaluate(CONDITION, whole, _benchmarks())]

    found = scan(CONDITION).rows

    assert len(expected) > 0, "the test data must give some matches to prove anything"
    pd.testing.assert_frame_equal(
        found[["symbol", "date"]].reset_index(drop=True),
        expected[["symbol", "date"]].reset_index(drop=True),
    )


def test_scan_on_one_day_keeps_only_that_day_and_counts_the_stocks(cache) -> None:
    result = scan(CONDITION, on_day=DAYS[-1])

    assert set(result.rows["date"]) <= {DAYS[-1]}
    assert result.stocks_scanned == len(SYMBOLS)
    assert result.day == DAYS[-1]
    assert result.seconds >= 0


def test_value_columns_are_computed_on_the_same_batch(cache) -> None:
    sma = parse_condition({"type": "indicator", "name": "sma", "params": {"length": 26}})
    whole = cache.sort_values(["symbol", "date"]).reset_index(drop=True)
    whole["expected"] = whole.groupby("symbol")["close"].transform(lambda s: s.rolling(26).mean())

    result = scan(CONDITION, on_day=DAYS[-1], values={"SMA 26": sma})

    merged = result.rows.merge(whole, on=["symbol", "date"])
    assert result.value_columns == ["SMA 26"]
    np.testing.assert_allclose(merged["SMA 26"], merged["expected"])


def test_scan_never_holds_more_than_one_batch(cache, monkeypatch: pytest.MonkeyPatch) -> None:
    """The scan must not read the whole file into one table (the old 500 MB pattern)."""

    def refuse(*_args, **_kwargs):
        raise AssertionError("scan read the whole cache at once")

    monkeypatch.setattr(pq, "read_table", refuse)
    monkeypatch.setattr(cache_reader, "read_history", refuse)

    result = scan(CONDITION, on_day=DAYS[-1], benchmarks=_benchmarks())
    assert result.stocks_scanned == len(SYMBOLS)


def test_scan_without_a_cache_is_empty() -> None:
    result = scan(CONDITION)
    assert result.rows.empty
    assert result.stocks_scanned == 0


# ---------------------------------------------------------------------------
# Time limit (decision 27): checked between batches, no partial answer
# ---------------------------------------------------------------------------
def test_a_tiny_time_limit_stops_the_scan_and_says_so(cache) -> None:
    with pytest.raises(ScanTimeLimitError) as stopped:
        scan(CONDITION, on_day=DAYS[-1], time_limit_seconds=0)

    # It stopped between batches: after the first one and before the last one.
    assert 0 < stopped.value.stocks_scanned < len(SYMBOLS)
    assert stopped.value.limit_seconds == 0
    message = str(stopped.value)
    assert "This scan was stopped after" in message
    assert "time limit is 0 s" in message
    assert "Simplify the condition" in message


def test_a_scan_that_read_its_last_batch_is_never_stopped(
    cache, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The clock is checked only before a next batch: one batch means it always finishes."""
    monkeypatch.setattr(settings, "CACHE_BATCH_ROWS", 10_000_000)

    result = scan(CONDITION, on_day=DAYS[-1], time_limit_seconds=0)

    assert result.stocks_scanned == len(SYMBOLS)


def test_a_scan_has_no_time_limit_unless_given_one(cache, monkeypatch: pytest.MonkeyPatch) -> None:
    """The CLI and scans over every day (on_day=None) pass no limit; the setting is only for
    the page, so even a zero setting does not stop them."""
    monkeypatch.setattr(settings, "SCAN_TIME_LIMIT_SECONDS", 0)
    monkeypatch.setattr(settings, "SCAN_TIME_LIMIT_MIN_SECONDS", 0)

    assert scan(CONDITION).stocks_scanned == len(SYMBOLS)
    assert scan(CONDITION, on_day=DAYS[-1]).stocks_scanned == len(SYMBOLS)


def test_load_with_indicators_streams_and_still_filters_dates(cache) -> None:
    loaded = cache_reader.load_with_indicators([ind("sma", length=5)], dates=[DAYS[-1]])

    assert sorted(loaded["symbol"]) == SYMBOLS
    expected = cache[cache["symbol"] == "AAA"]["close"].tail(5).mean()
    assert loaded.loc[loaded["symbol"] == "AAA", "sma_close_5"].iloc[0] == pytest.approx(expected)


# ---------------------------------------------------------------------------
# explain, value_parts, describe
# ---------------------------------------------------------------------------
def test_explain_matches_the_scan_for_a_matching_stock(cache) -> None:
    match = scan(CONDITION, on_day=DAYS[-1]).rows
    if match.empty:
        pytest.skip("no match on the last day with this seed")
    symbol = match["symbol"].iloc[0]
    history = cache[cache["symbol"] == symbol]

    lines = explain(CONDITION, history)

    assert len(lines) == 4
    assert all(line["passed"] for line in lines)
    assert all(line["left"] is not None for line in lines)


def test_explain_says_which_part_failed(cache) -> None:
    always_false = parse_condition(
        {
            "type": "group",
            "mode": "any",
            "children": [
                {
                    "type": "compare",
                    "op": ">",
                    "left": {"type": "field", "name": "close"},
                    "right": {"type": "number", "value": 1e9},
                },
                {
                    "type": "compare",
                    "op": ">",
                    "left": {"type": "field", "name": "close"},
                    "right": {"type": "number", "value": 0},
                },
            ],
        }
    )
    lines = explain(always_false, cache[cache["symbol"] == "AAA"])

    assert [line["passed"] for line in lines] == [False, True]
    assert lines[0]["right"] == 1e9


def test_value_parts_name_the_numbers_the_condition_compares() -> None:
    parts = value_parts(CONDITION)

    assert "EMA(close, 12)" in parts
    assert "SMA(close, 26)" in parts
    assert "SMA(RSI(close, 9), 5)" in parts
    assert "close" not in parts  # a plain field is already a column
    assert "40" not in parts  # constants are not columns
    assert len(value_parts(CONDITION, limit=2)) == 2


def test_describe_reads_like_the_condition() -> None:
    children = top_level_parts(CONDITION)

    assert describe(children[0]) == "EMA(close, 12) > SMA(close, 26)"
    assert describe(children[2]) == "close ≥ 0.9 × max(high, 20) [1 day ago]"
    assert describe(children[3]) == "close [3 days ago] > NIFTY 500 close × 0.001"
    assert describe(CONDITION) == "all of 4 parts"
    assert uses_index(CONDITION)
    assert not uses_index(children[0])
    assert len(list(iter_parts(children[0]))) == 3


def test_describe_crossings_and_functions() -> None:
    part = parse_condition(
        {
            "type": "compare",
            "op": "crossed_above",
            "left": {"type": "func", "name": "abs", "arg": {"type": "field", "name": "close"}},
            "right": {
                "type": "indicator",
                "name": "sma",
                "params": {"length": 20},
                "source": {"type": "field", "name": "volume"},
                "days_ago": 2,
            },
        }
    )
    assert describe(part) == "abs(close) crosses above SMA(volume, 20) [2 days ago]"


def test_latest_day_comes_from_the_meta_file(cache) -> None:
    assert cache_reader.latest_day() == DAYS[-1]
    assert isinstance(cache_reader.latest_day(), date)


def test_scan_reads_no_more_rows_than_the_switched_on_rules_need(
    cache, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A switched-off sma(200) rule must not make the one-day scan read 200 rows per stock."""
    close_positive = {
        "type": "compare",
        "op": ">",
        "left": {"type": "field", "name": "close"},
        "right": {"type": "number", "value": 0},
    }
    off_sma = {
        "type": "compare",
        "op": ">",
        "left": {"type": "field", "name": "close"},
        "right": {"type": "indicator", "name": "sma", "params": {"length": 200}},
        "enabled": False,
    }
    tree = parse_condition({"type": "group", "mode": "all", "children": [close_positive, off_sma]})
    asked: list[int | None] = []
    real = cache_reader.iter_stock_batches

    def spy(**kwargs):
        asked.append(kwargs["last_rows"])
        return real(**kwargs)

    monkeypatch.setattr(cache_reader, "iter_stock_batches", spy)

    result = scan(tree, on_day=DAYS[-1])

    assert asked == [1]
    assert result.stocks_scanned == len(SYMBOLS)
    assert len(result.rows) == len(SYMBOLS)  # close > 0 holds for every stock


# ---------------------------------------------------------------------------
# explain_tree (by path, switch-aware)
# ---------------------------------------------------------------------------
def _close_over(value: float, **extra: object) -> dict:
    return {
        "type": "compare",
        "op": ">",
        "left": {"type": "field", "name": "close"},
        "right": {"type": "number", "value": value},
        **extra,
    }


def _group(mode: str, *children: dict, **extra: object) -> dict:
    return {"type": "group", "mode": mode, "children": list(children), **extra}


def test_explain_tree_paths_and_values(cache) -> None:
    tree = parse_condition(
        _group(
            "all",
            _close_over(1),
            _close_over(1e9, enabled=False),
            _group("any", _close_over(1e9), _close_over(0)),
        )
    )
    history = cache[cache["symbol"] == "AAA"]

    lines = explain_tree(tree, history)

    assert [line["path"] for line in lines] == ["", "0", "1", "2", "2.0", "2.1"]
    assert all(set(line) == {"path", "text", "on", "passed", "left", "right"} for line in lines)
    assert [line["passed"] for line in lines] == [True, True, None, True, False, True]
    assert [line["on"] for line in lines] == [True, True, False, True, True, True]
    last_close = float(history.sort_values("date")["close"].iloc[-1])
    assert lines[1]["left"] == pytest.approx(last_close)
    assert lines[1]["right"] == 1.0
    assert lines[4]["right"] == 1e9
    assert lines[0]["left"] is None and lines[3]["right"] is None
    assert lines[2]["left"] is None and lines[2]["right"] is None


def test_explain_tree_group_with_every_child_off(cache) -> None:
    tree = parse_condition(
        _group(
            "all",
            _close_over(1),
            _group("any", _close_over(1, enabled=False), _close_over(2, enabled=False)),
        )
    )

    lines = explain_tree(tree, cache[cache["symbol"] == "AAA"])

    assert [(line["path"], line["on"], line["passed"]) for line in lines] == [
        ("", True, True),
        ("0", True, True),
        ("1", False, None),
        ("1.0", False, None),
        ("1.1", False, None),
    ]


def test_explain_tree_children_of_an_off_group_are_off(cache) -> None:
    tree = parse_condition(
        _group("all", _close_over(1), _group("any", _close_over(1), _close_over(2), enabled=False))
    )

    lines = explain_tree(tree, cache[cache["symbol"] == "AAA"])

    assert [(line["on"], line["passed"]) for line in lines] == [
        (True, True),
        (True, True),
        (False, None),
        (False, None),
        (False, None),
    ]
    assert all(line["left"] is None for line in lines[2:])


def test_explain_tree_a_nan_side_is_none(cache) -> None:
    tree = parse_condition(_group("all", _close_over(1)))
    history = cache[cache["symbol"] == "AAA"].copy()
    history.loc[history.index[-1], "close"] = np.nan

    line = explain_tree(tree, history)[1]

    assert line["left"] is None
    assert line["right"] == 1.0
    assert line["passed"] is False


def test_explain_tree_empty_history_has_no_verdicts(cache) -> None:
    tree = parse_condition(_group("all", _close_over(1), _close_over(2, enabled=False)))

    lines = explain_tree(tree, cache.iloc[0:0])

    assert [line["path"] for line in lines] == ["", "0", "1"]
    assert all(line["passed"] is None and line["left"] is None for line in lines)


def test_explain_tree_numbers_are_plain_floats(cache) -> None:
    tree = parse_condition(_group("all", _close_over(1)))

    lines = explain_tree(tree, cache[cache["symbol"] == "AAA"])

    assert type(lines[1]["left"]) is float
    assert type(lines[1]["right"]) is float
    assert type(lines[1]["passed"]) is bool
    json.dumps(lines)


def _strip_labels(node: dict) -> dict:
    """The same tree without any group label."""
    out = {key: value for key, value in node.items() if key != "label"}
    if "children" in out:
        out["children"] = [_strip_labels(child) for child in out["children"]]
    return out


@pytest.mark.parametrize(
    "path", sorted(Path("strategies/library").glob("*.json")), ids=lambda p: p.name
)
def test_library_labels_do_not_change_scan_results(cache, path: Path) -> None:
    raw = json.loads(path.read_text())["entry"]["condition"]
    labelled = parse_condition(raw)
    plain = parse_condition(_strip_labels(raw))

    with_labels = scan(labelled, on_day=DAYS[-1], with_counts=True)
    without = scan(plain, on_day=DAYS[-1], with_counts=True)

    pd.testing.assert_frame_equal(
        with_labels.rows.reset_index(drop=True), without.rows.reset_index(drop=True)
    )
    # The fake prices match no library rule set as a whole, so also compare how many stocks
    # pass each rule: that is what would move if a label leaked into the evaluation.
    assert with_labels.part_counts == without.part_counts
    assert any(n for per_series in with_labels.part_counts.values() for n in per_series.values())
