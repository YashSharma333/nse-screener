"""The fast "whole column" paths of roll and shift equal the per-stock groupby versions.

Why it matters: every indicator, the cache build and the scan run through these helpers. The
fast path is only right because each stock is one block of rows; these tests prove it gives the
groupby answer (including gaps, short stocks and NaN) and falls back when the blocks are broken.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from src.computation.indicators.calculator import wma
from src.computation.indicators.grouped import roll, row_in_stock, shift


def _table(seed: int = 3) -> pd.DataFrame:
    """Stocks of very different lengths (1 to 40 rows) and price levels, with some NaN."""
    rng = np.random.default_rng(seed)
    frames = []
    for number, rows in enumerate([40, 1, 7, 25, 3, 40]):
        values = rng.normal(10 ** (number % 4), 5, rows)
        values[rng.random(rows) < 0.1] = np.nan
        frames.append(pd.DataFrame({"symbol": f"S{number}", "value": values}))
    return pd.concat(frames, ignore_index=True)


def _reference_roll(df: pd.DataFrame, length: int, stat: str) -> pd.Series:
    rolled = df.groupby("symbol", sort=False)["value"].rolling(length, min_periods=length)
    return getattr(rolled, stat)().reset_index(level=0, drop=True).sort_index()


@pytest.mark.parametrize("stat", ["mean", "max", "min", "sum", "std"])
@pytest.mark.parametrize("length", [1, 2, 5, 20])
def test_fast_roll_equals_the_per_stock_rolling(stat: str, length: int) -> None:
    df = _table()

    fast = roll(df, df["value"], length, stat)

    np.testing.assert_allclose(fast, _reference_roll(df, length, stat), rtol=1e-9, atol=1e-9)


@pytest.mark.parametrize("periods", [0, 1, 3, 30])
def test_fast_shift_equals_the_per_stock_shift(periods: int) -> None:
    df = _table()

    fast = shift(df, df["value"], periods)

    expected = df.groupby("symbol", sort=False)["value"].shift(periods)
    pd.testing.assert_series_equal(fast, expected)


def test_shift_keeps_a_true_false_column_and_its_unknowns() -> None:
    df = pd.DataFrame({"symbol": ["A", "A", "B", "B"]})
    flags = pd.Series([True, False, True, None], dtype="boolean", index=[10, 11, 12, 13])
    df.index = flags.index

    moved = shift(df, flags, 1)

    assert moved.dtype == "boolean"
    assert list(moved.index) == [10, 11, 12, 13]
    assert moved.isna().tolist() == [True, False, True, False]
    assert bool(moved.iloc[1]) is True  # A's first value moved to its second row


def test_a_broken_block_order_falls_back_to_the_groupby_answer() -> None:
    """A stock whose rows are split (A, B, A) cannot use the fast path; the answer stays right."""
    df = pd.DataFrame({"symbol": ["A", "A", "B", "B", "A"], "value": [1.0, 2, 10, 20, 3]})

    assert row_in_stock(df) is None
    assert roll(df, df["value"], 2, "sum").tolist()[4] == 5.0  # A's 2nd and 3rd rows
    assert shift(df, df["value"], 1).tolist()[4] == 2.0


def test_a_smaller_min_periods_uses_the_per_stock_path() -> None:
    df = pd.DataFrame({"symbol": ["A", "B", "B"], "value": [1.0, 10.0, 20.0]})

    result = roll(df, df["value"], 3, "sum", min_periods=1)

    assert result.tolist() == [1.0, 10.0, 30.0]  # B never sees A's row


def test_row_in_stock_counts_from_zero_in_each_block() -> None:
    df = pd.DataFrame({"symbol": ["A", "A", "A", "B", "C", "C"]})

    assert row_in_stock(df).tolist() == [0, 1, 2, 0, 0, 1]
    assert row_in_stock(pd.DataFrame({"x": [1, 2]})).tolist() == [0, 1]  # one stock, no symbol
    assert row_in_stock(pd.DataFrame({"symbol": []})).tolist() == []


@pytest.mark.parametrize("length", [1, 3, 10])
def test_fast_wma_equals_the_per_stock_weighted_average(length: int) -> None:
    df = _table().rename(columns={"value": "close"})
    weights = np.arange(1, length + 1)

    fast = wma(df, length=length)

    reference = (
        df.groupby("symbol", sort=False)["close"]
        .rolling(length, min_periods=length)
        .apply(lambda window: np.dot(window, weights) / weights.sum(), raw=True)
        .reset_index(level=0, drop=True)
        .sort_index()
    )
    np.testing.assert_allclose(fast, reference, rtol=1e-12, atol=1e-12)


def test_a_stocks_rolling_std_does_not_depend_on_the_stocks_before_it() -> None:
    """Regression: the fast std ran pandas' running sums down the whole column, so the error
    built up over a long stock leaked into the next one, and its Bollinger bands changed with
    the batch it was computed in (ELGIEQUIP failed the cache check on 10 Dec 2026)."""
    walk = np.random.default_rng(0).normal(0, 300, 3000).cumsum() / 5
    long_stock = pd.DataFrame({"symbol": "LONG", "value": np.round(3000 + walk, 2)})
    drift = np.random.default_rng(11).normal(0, 0.01, 60).cumsum() / 10
    alone = pd.DataFrame({"symbol": "CHEAP", "value": np.round(0.5 + drift, 2)})
    mixed = pd.concat([long_stock, alone], ignore_index=True)

    std_alone = roll(alone, alone["value"], 20, "std").to_numpy()
    std_mixed = roll(mixed, mixed["value"], 20, "std").to_numpy()[len(long_stock) :]

    assert std_alone[19] == 0.0  # 20 equal closes: no spread at all
    np.testing.assert_array_equal(std_mixed, std_alone)


def test_fast_rolling_std_is_each_windows_own_sample_std() -> None:
    df = _table()
    df["value"] = df["value"] * 1_000 + 50_000  # large level, small spread: hard for running sums

    fast = roll(df, df["value"], 5, "std").to_numpy()

    expected = np.full(len(df), np.nan)
    for _, rows in df.groupby("symbol", sort=False).indices.items():
        values = df["value"].to_numpy()[rows]
        for end in range(4, len(rows)):
            expected[rows[end]] = np.std(values[end - 4 : end + 1], ddof=1)
    np.testing.assert_allclose(fast, expected, rtol=1e-12, atol=0)
