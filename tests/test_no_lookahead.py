"""The engine never uses tomorrow's data, and the same question always gets the same answer.

CLAUDE.md: "a value on day t may only use data up to the close of t". These tests cut the future
off a table and check that nothing the engine says about the past changes. They run on seeded
random walks, so a failure is a real look-ahead and the same on every run.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from config import settings
from src.computation.indicators.resolver import REGISTRY, compute_indicator, ind
from src.conditions import evaluate, parse_condition
from src.conditions.scan import scan

N_STOCKS = 40
DAYS = list(pd.bdate_range("2024-01-01", periods=400).date)
CUT_POSITIONS = (130, 260, 399)  # day numbers at which the future is cut off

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
                "left": {"type": "field", "name": "close", "days_ago": 3},
                "right": {
                    "type": "math",
                    "op": "*",
                    "left": {"type": "index", "index": "NIFTY 500", "days_ago": 2},
                    "right": {"type": "number", "value": 0.001},
                },
            },
            {
                "type": "compare",
                "op": ">=",
                "left": {"type": "field", "name": "close"},
                "right": {
                    "type": "math",
                    "op": "*",
                    "left": {"type": "number", "value": 0.8},
                    "right": {
                        "type": "window",
                        "stat": "max",
                        "length": 50,
                        "source": {"type": "field", "name": "high"},
                        "days_ago": 1,
                    },
                },
            },
        ],
    }
)


def _prices() -> pd.DataFrame:
    rng = np.random.default_rng(7)
    frames = []
    for number in range(N_STOCKS):
        close = 100 + np.cumsum(rng.normal(0.1 * (number % 5 - 2), 1.5, len(DAYS)))
        close = np.maximum(close, 5.0)
        frames.append(
            pd.DataFrame(
                {
                    "symbol": f"S{number:03d}",
                    "date": DAYS,
                    "series": "EQ",
                    "open": close * 0.999,
                    "high": close + 1.0,
                    "low": close - 1.0,
                    "close": close,
                    "volume": rng.integers(1_000, 50_000, len(DAYS)).astype(float),
                    "market_cap": 1e10 * (number + 1),
                }
            )
        )
    return pd.concat(frames, ignore_index=True)


def _benchmarks() -> pd.DataFrame:
    rng = np.random.default_rng(11)
    close = 20000 + np.cumsum(rng.normal(5, 80, len(DAYS)))
    return pd.DataFrame({"index_code": "NIFTY 500", "date": DAYS, "close": close})


@pytest.fixture(scope="module")
def prices() -> pd.DataFrame:
    return _prices()


def _compute(table: pd.DataFrame, name: str) -> pd.Series:
    return compute_indicator(table.copy(), ind(name))


@pytest.mark.parametrize("name", sorted(REGISTRY))
def test_every_indicator_ignores_the_future(prices: pd.DataFrame, name: str) -> None:
    full = _compute(prices, name)
    for position in CUT_POSITIONS:
        cut = prices[prices["date"] <= DAYS[position]]
        pd.testing.assert_series_equal(
            _compute(cut, name),
            full.loc[cut.index],
            check_names=False,
            rtol=1e-9,
            atol=1e-9,
        )


def test_a_condition_on_a_day_ignores_later_rows(prices: pd.DataFrame) -> None:
    benchmarks = _benchmarks()
    full = evaluate(CONDITION, prices.copy(), benchmarks)
    assert full.any(), "the condition must match something, or this test proves nothing"
    for position in CUT_POSITIONS:
        last = DAYS[position]
        cut = prices[prices["date"] <= last]
        cut_answer = evaluate(CONDITION, cut.copy(), benchmarks[benchmarks["date"] <= last])
        pd.testing.assert_series_equal(cut_answer, full.loc[cut.index], check_names=False)


# ---------------------------------------------------------------------------
# scan() on the cache
# ---------------------------------------------------------------------------
@pytest.fixture
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, prices: pd.DataFrame) -> pd.DataFrame:
    path = tmp_path / "indicators.parquet"
    table = pa.Table.from_pandas(prices, preserve_index=False)
    pq.write_table(table, path, row_group_size=1500)  # row groups cut through stocks
    _benchmarks().to_parquet(tmp_path / "benchmarks.parquet", index=False)
    monkeypatch.setattr(settings, "INDICATORS_CACHE_PATH", path)
    monkeypatch.setattr(settings, "BENCHMARKS_CACHE_PATH", tmp_path / "benchmarks.parquet")
    monkeypatch.setattr(settings, "CACHE_BATCH_ROWS", 1)
    return prices


def _keys(rows: pd.DataFrame) -> list[tuple[str, date]]:
    return sorted(zip(rows["symbol"], rows["date"], strict=True))


def test_a_scan_on_a_past_day_equals_that_day_of_the_all_days_scan(cache) -> None:
    everything = _keys(scan(CONDITION).rows)
    assert everything, "the condition must match something, or this test proves nothing"
    for position in CUT_POSITIONS:
        day = DAYS[position]
        one_day = _keys(scan(CONDITION, on_day=day).rows)
        assert one_day == [pair for pair in everything if pair[1] == day]


def test_the_same_scan_twice_gives_the_same_rows(cache) -> None:
    first = scan(CONDITION)
    second = scan(CONDITION)
    pd.testing.assert_frame_equal(first.rows, second.rows)
    assert first.stocks_scanned == second.stocks_scanned


def test_the_size_of_a_batch_does_not_change_the_answer(
    cache, monkeypatch: pytest.MonkeyPatch
) -> None:
    small = _keys(scan(CONDITION).rows)
    monkeypatch.setattr(settings, "CACHE_BATCH_ROWS", 10**9)
    large = _keys(scan(CONDITION).rows)
    assert small == large
