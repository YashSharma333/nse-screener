"""The scan speed-ups must never change an answer.

- A one-day scan reads only each stock's newest rows (``history.rows_needed``); its matches and
  values must equal those of the whole history.
- Bigger batches (``settings.CACHE_BATCH_ROWS``) still hold whole stocks.
- A part repeated in a condition is computed once per batch (the evaluator's memo).
"""

from __future__ import annotations

import functools
import json
import math
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from config import settings
from src.computation import cache_reader
from src.computation.indicators import resolver
from src.conditions import evaluate, evaluate_number, parse_condition
from src.conditions.history import rows_needed
from src.conditions.nodes import INDICATOR_NAMES, IndicatorNode
from src.conditions.scan import rows_needed_for, scan

SYMBOLS = ["AAA", "BBB", "CCC", "DDD", "EEE"]
DAYS = list(pd.bdate_range("2024-01-01", periods=420).date)
SHORT = "EEE"  # a stock listed late: fewer rows than any look-back below


def _prices() -> pd.DataFrame:
    """Seeded random walks; EEE has only its last 60 days."""
    rng = np.random.default_rng(11)
    frames = []
    for number, symbol in enumerate(SYMBOLS):
        days = DAYS[-60:] if symbol == SHORT else DAYS
        close = 100 * (number + 1) + np.cumsum(rng.normal(0.2, 1.5, len(days)))
        frames.append(
            pd.DataFrame(
                {
                    "symbol": symbol,
                    "date": days,
                    "series": "EQ",
                    "open": close - 0.5,
                    "high": close + rng.uniform(0.5, 2.0, len(days)),
                    "low": close - rng.uniform(0.5, 2.0, len(days)),
                    "close": close,
                    "volume": rng.uniform(1e5, 5e5, len(days)),
                    "market_cap": 1e10,
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


@pytest.fixture
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> pd.DataFrame:
    prices = _prices()
    path = tmp_path / "indicators.parquet"
    table = pa.Table.from_pandas(prices, preserve_index=False)
    table = table.set_column(
        table.schema.get_field_index("date"), "date", pa.array(prices["date"], pa.date32())
    )
    pq.write_table(table, path, row_group_size=300)  # row groups cut through stocks
    path.with_suffix(".meta.json").write_text(json.dumps({"db_max_date": str(DAYS[-1])}))
    monkeypatch.setattr(settings, "INDICATORS_CACHE_PATH", path)
    monkeypatch.setattr(settings, "CACHE_BATCH_ROWS", 1)
    return prices.sort_values(["symbol", "date"]).reset_index(drop=True)


def _indicator(name: str, **params) -> dict:
    return {"type": "indicator", "name": name, "params": params}


# Every smoothing indicator (EMA, RSI, ATR, MACD) plus windows, a nested WMA and a cross.
CONDITION = parse_condition(
    {
        "type": "group",
        "mode": "any",
        "children": [
            {
                "type": "compare",
                "op": ">",
                "left": _indicator("ema", length=12),
                "right": _indicator("sma", length=50),
            },
            {
                "type": "compare",
                "op": "crossed_above",
                "left": _indicator("rsi", length=9),
                "right": {
                    "type": "indicator",
                    "name": "wma",
                    "params": {"length": 21},
                    "source": _indicator("rsi", length=9),
                },
            },
            {
                "type": "compare",
                "op": ">",
                "left": _indicator("atr", length=14),
                "right": {"type": "number", "value": 1.5},
            },
            {
                "type": "compare",
                "op": ">",
                "left": _indicator("macd", output="histogram"),
                "right": {"type": "number", "value": 0},
            },
        ],
    }
)
VALUES = {
    "ema": parse_condition(_indicator("ema", length=12)),
    "rsi": parse_condition(_indicator("rsi", length=9)),
    "atr": parse_condition(_indicator("atr", length=14)),
    "macd": parse_condition(_indicator("macd", output="histogram")),
    "high": parse_condition(
        {"type": "window", "stat": "max", "length": 60, "source": {"type": "field", "name": "high"}}
    ),
}


def _expected(whole: pd.DataFrame, day: date) -> pd.DataFrame:
    """The condition and values evaluated on every stock's WHOLE history, kept on ``day``."""
    mask = evaluate(CONDITION, whole) & (whole["date"] == day)
    found = whole[mask].copy()
    for name, part in VALUES.items():
        found[name] = evaluate_number(part, whole)[mask].to_numpy()
    return found.reset_index(drop=True)


# ---------------------------------------------------------------------------
# rows_needed
# ---------------------------------------------------------------------------
def _rows(part: dict) -> int | None:
    return rows_needed(parse_condition(part))


def _smoothing(alpha: float) -> int:
    return math.ceil(math.log(settings.SCAN_HISTORY_TOLERANCE) / math.log(1.0 - alpha))


def test_windows_and_days_ago_need_exactly_their_rows() -> None:
    assert _rows({"type": "field", "name": "close"}) == 1
    assert _rows({"type": "field", "name": "close", "days_ago": 3}) == 4
    assert _rows(_indicator("sma", length=50)) == 50
    assert _rows({**_indicator("sma", length=20), "days_ago": 1}) == 21
    window = {"type": "window", "stat": "max", "length": 252, "days_ago": 1}
    assert _rows({**window, "source": {"type": "field", "name": "high"}}) == 253
    assert _rows(_indicator("percent_change", length=5)) == 6


def test_smoothing_indicators_get_enough_rows_to_forget_older_history() -> None:
    assert _rows(_indicator("ema", length=20)) == _smoothing(2 / 21)
    assert _rows(_indicator("rsi", length=9)) == 1 + _smoothing(1 / 9)
    assert _rows(_indicator("atr", length=14)) == 1 + _smoothing(1 / 14)
    assert _rows(_indicator("ema", length=1)) == 1  # alpha 1: no memory at all


def test_nesting_and_crosses_add_their_look_backs() -> None:
    rsi_rows = _rows(_indicator("rsi", length=9))
    nested = {**_indicator("wma", length=21), "source": _indicator("rsi", length=9)}
    assert _rows(nested) == rsi_rows + 20
    cross = {
        "type": "compare",
        "op": "crossed_above",
        "left": {"type": "field", "name": "close"},
        "right": _indicator("sma", length=50),
    }
    assert _rows(cross) == 51


def test_a_group_needs_its_longest_part() -> None:
    assert rows_needed(CONDITION) == max(rows_needed(part) for part in CONDITION.children)


def test_every_indicator_has_a_known_look_back() -> None:
    """A new indicator must be added to history.py, or one-day scans read everything."""
    for name in INDICATOR_NAMES:
        assert rows_needed(parse_condition(_indicator(name))) is not None, name


def test_an_unknown_indicator_means_the_whole_history() -> None:
    unknown = IndicatorNode.model_construct(type="indicator", name="not_yet", params={})
    assert rows_needed(unknown) is None
    assert rows_needed_for([CONDITION, unknown]) is None


def test_the_tolerance_comes_from_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    strict = _rows(_indicator("ema", length=20))
    monkeypatch.setattr(settings, "SCAN_HISTORY_TOLERANCE", 1e-3)
    assert _rows(_indicator("ema", length=20)) < strict


# ---------------------------------------------------------------------------
# A one-day scan on recent rows == the whole history
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("day", [DAYS[-1], DAYS[-30]], ids=["newest day", "an older day"])
def test_one_day_scan_on_recent_rows_equals_the_whole_history(cache, day) -> None:
    expected = _expected(cache, day)

    found = scan(CONDITION, on_day=day, values=VALUES).rows.reset_index(drop=True)

    assert len(expected) >= 2, "the test data must give some matches to prove anything"
    assert found["symbol"].tolist() == expected["symbol"].tolist()
    for name in VALUES:
        np.testing.assert_allclose(found[name], expected[name], rtol=1e-9, err_msg=name)


def test_one_day_scan_really_reads_fewer_rows(cache, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[pd.DataFrame] = []
    original = cache_reader.iter_stock_batches

    def spying(*args, **kwargs):
        for batch in original(*args, **kwargs):
            seen.append(batch)
            yield batch

    monkeypatch.setattr(cache_reader, "iter_stock_batches", spying)
    scan(CONDITION, on_day=DAYS[-1], values=VALUES)

    rows = pd.concat(seen).groupby("symbol").size()
    needed = rows_needed_for([CONDITION, *VALUES.values()])
    assert needed < len(DAYS)
    assert (rows.drop(SHORT) == needed).all()
    assert rows[SHORT] == 60  # a short stock keeps all its rows


def test_every_day_scan_still_reads_the_whole_history(cache) -> None:
    whole = evaluate(CONDITION, cache)
    found = scan(CONDITION).rows
    assert len(found) == int(whole.sum())


# ---------------------------------------------------------------------------
# iter_stock_batches: until, last_rows, batch size
# ---------------------------------------------------------------------------
def test_until_leaves_out_later_days(cache) -> None:
    batches = list(cache_reader.iter_stock_batches(columns=["close"], until=DAYS[-10]))
    days = pd.concat(batches)["date"]
    assert days.max() == DAYS[-10]


def test_last_rows_keeps_each_stocks_newest_rows(cache) -> None:
    batches = list(
        cache_reader.iter_stock_batches(columns=["close"], until=DAYS[-5], last_rows=100)
    )
    table = pd.concat(batches)
    for symbol, rows in table.groupby("symbol"):
        whole = cache[(cache["symbol"] == symbol) & (cache["date"] <= DAYS[-5])]
        assert rows["date"].tolist() == whole["date"].tolist()[-100:]


@pytest.mark.parametrize("batch_rows", [1, 500, 10_000])
def test_any_batch_size_gives_whole_sorted_stocks(
    cache, monkeypatch: pytest.MonkeyPatch, batch_rows: int
) -> None:
    monkeypatch.setattr(settings, "CACHE_BATCH_ROWS", batch_rows)
    batches = list(cache_reader.iter_stock_batches(columns=["close"]))

    seen = [symbol for batch in batches for symbol in batch["symbol"].unique()]
    assert sorted(seen) == SYMBOLS  # every stock exactly once, so whole
    pd.testing.assert_frame_equal(
        pd.concat(batches, ignore_index=True), cache[batches[0].columns], check_dtype=False
    )
    if batch_rows == 10_000:
        assert len(batches) == 1


def test_batches_hold_symbols_as_plain_python_strings(cache) -> None:
    """Regression: inserting the symbols let pandas turn them back into an Arrow column, which
    every indicator then converted again (a third of a scan's time)."""
    batch = next(cache_reader.iter_stock_batches(columns=["close"]))
    assert batch["symbol"].dtype == object


def test_batch_settings_have_their_defaults() -> None:
    assert settings.CACHE_BATCH_ROWS == 40_000
    assert settings.SCAN_HISTORY_TOLERANCE == 1e-10


# ---------------------------------------------------------------------------
# The memo: a repeated part is computed once per batch
# ---------------------------------------------------------------------------
def test_a_repeated_indicator_is_computed_once(cache, monkeypatch: pytest.MonkeyPatch) -> None:
    sma_50 = _indicator("sma", length=50)
    close = {"type": "field", "name": "close"}
    condition = parse_condition(
        {
            "type": "group",
            "mode": "all",
            "children": [
                {"type": "compare", "op": ">", "left": close, "right": sma_50},
                {"type": "compare", "op": ">", "left": sma_50, "right": _indicator("ema")},
                {"type": "compare", "op": "<", "left": sma_50, "right": {**close, "days_ago": 1}},
            ],
        }
    )

    calls: list[int] = []
    original = resolver.REGISTRY["sma"]

    @functools.wraps(original)  # keeps the signature the resolver reads
    def counting(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)

    monkeypatch.setitem(resolver.REGISTRY, "sma", counting)

    with_memo = evaluate(condition, cache)
    assert len(calls) == 1
    shared: dict = {}
    evaluate(condition, cache, memo=shared)
    evaluate_number(parse_condition(sma_50), cache, memo=shared)
    assert len(calls) == 2  # one more evaluation, and the value column reused it

    # the answer is the one each compare gives on its own
    alone = [evaluate(part, cache) for part in condition.children]
    pd.testing.assert_series_equal(with_memo, alone[0] & alone[1] & alone[2])
