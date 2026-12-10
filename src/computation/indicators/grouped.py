"""
The shared "inside each stock" helpers of the indicator functions (CL-23)
=========================================================================
Every rolling, ewm and shift in the indicator package runs through these, so one stock never
sees another stock's rows and the checks (a column must exist, ``length`` must be 1 or more)
are written once. ``calculator.py`` and ``price_helpers.py`` import from here.
"""

from __future__ import annotations

import numpy as np
import pandas as pd


def check_length(length: int, name: str = "length") -> None:
    """Reject a window that is not a whole number of at least 1."""
    if isinstance(length, bool) or not isinstance(length, (int, np.integer)) or length < 1:
        raise ValueError(f"{name} must be a whole number of at least 1, got {length!r}")


def require(df: pd.DataFrame, *columns: str) -> None:
    """Raise a clear KeyError when a needed column is not in the table."""
    missing = [name for name in columns if name not in df.columns]
    if missing:
        raise KeyError(f"Missing column(s) {missing}; the table has {list(df.columns)}")


def check_days_ago(days_ago: int) -> None:
    """Reject a look-back that is not a whole number of 0 or more (0 means today)."""
    if isinstance(days_ago, bool) or not isinstance(days_ago, (int, np.integer)) or days_ago < 0:
        raise ValueError(f"days_ago must be a whole number of 0 or more, got {days_ago!r}")


def check_output(output: str, allowed: tuple[str, ...]) -> None:
    if output not in allowed:
        raise ValueError(f"output must be one of {list(allowed)}, got {output!r}")


def stock_keys(df: pd.DataFrame) -> np.ndarray:
    """The stock of every row (one constant key when the table has no ``symbol`` column)."""
    if "symbol" in df.columns:
        return df["symbol"].to_numpy()
    return np.zeros(len(df), dtype=np.int8)


def in_table_order(df: pd.DataFrame, grouped: pd.Series) -> pd.Series:
    """Put a groupby-rolling/ewm result (stock by stock) back in the table's row order."""
    codes = pd.factorize(stock_keys(df))[0]
    order = np.argsort(codes, kind="stable")  # same order groupby(sort=False) produced
    values = np.empty(len(df), dtype=float)
    values[order] = grouped.to_numpy(dtype=float)
    return pd.Series(values, index=df.index)


def row_in_stock(df: pd.DataFrame) -> np.ndarray | None:
    """Each row's position inside its stock (0 = the stock's first row), or None when a stock's
    rows are not next to each other (then the fast paths below cannot be used).

    Why: the indicator tables are sorted by symbol, then date, so every stock is one block of
    rows. A window that needs ``length`` rows and starts at row ``length - 1`` of its block then
    lies entirely inside that stock, so a plain rolling over the whole column gives the same
    numbers as a groupby-rolling, without pandas' per-group overhead (about 10x faster).
    """
    keys = stock_keys(df)
    if len(keys) == 0:
        return np.zeros(0, dtype=np.int64)
    global _last_layout
    remembered = _last_layout  # read once: another thread may replace it meanwhile
    if remembered is not None and _same_values(remembered[0], keys):
        return remembered[1]
    position = _block_positions(keys)
    # One condition calls this dozens of times on the same batch: remember the last answer.
    # The keys array itself is kept, so its memory cannot be reused by another array while
    # remembered (the symbol column is never changed in place).
    _last_layout = (keys, position)
    return position


# The last stock layout computed by ``row_in_stock``: (keys array, positions) or None.
_last_layout: tuple[np.ndarray, np.ndarray | None] | None = None


def _same_values(remembered: np.ndarray, keys: np.ndarray) -> bool:
    """True when ``keys`` is the remembered array or a view of exactly the same data."""
    if remembered is keys:
        return True
    return (
        remembered.shape == keys.shape
        and remembered.dtype == keys.dtype
        and remembered.__array_interface__["data"] == keys.__array_interface__["data"]
        and remembered.strides == keys.strides
    )


def _block_positions(keys: np.ndarray) -> np.ndarray | None:
    """Positions inside each block of equal keys, or None when a key appears in two blocks."""
    starts = np.empty(len(keys), dtype=bool)
    starts[0] = True
    starts[1:] = keys[1:] != keys[:-1]
    block = np.cumsum(starts) - 1
    if block[-1] + 1 != len(pd.unique(keys)):
        return None  # some stock appears in two separate blocks
    first_row = np.flatnonzero(starts)
    return np.arange(len(keys)) - first_row[block]


def roll(
    df: pd.DataFrame, series: pd.Series, length: int, stat: str, min_periods: int | None = None
) -> pd.Series:
    """Rolling ``stat`` ("mean", "max", "min", "sum", "std") of ``series`` inside each stock."""
    values = series.astype(float)
    position = row_in_stock(df) if min_periods in (None, length) else None
    if position is not None:
        # Fast path: one rolling over the whole column; the first length-1 rows of each stock
        # would reach into the previous stock, so they are unknown (as in a per-stock rolling).
        if stat == "std":
            result = _window_std(values.to_numpy(dtype=float, na_value=np.nan), length)
        else:
            rolled = values.reset_index(drop=True).rolling(length, min_periods=length)
            result = getattr(rolled, stat)().to_numpy(dtype=float, copy=True)
        result[position < length - 1] = np.nan
        return pd.Series(result, index=df.index)
    window = values.groupby(stock_keys(df), sort=False)
    rolled = window.rolling(length, min_periods=length if min_periods is None else min_periods)
    return in_table_order(df, getattr(rolled, stat)())


# Windows per block in _window_std: about 16 MB of float64 at a time on the 1 GB server.
_STD_CHUNK_VALUES = 2_000_000


def _window_std(values: np.ndarray, length: int) -> np.ndarray:
    """Sample std (ddof=1) of every ``length``-row window ending at each row; NaN before.

    Each window is computed on its own, from its own values only. pandas' rolling std keeps
    running sums down the column, so its rounding error carries from one stock into the next:
    a stock's Bollinger bands then depended on which other stocks were in the batch. Values
    are measured from the window's first value, so a window of equal values is exactly 0.
    """
    result = np.full(len(values), np.nan)
    if length < 2 or len(values) < length:
        return result  # one value has no sample spread (pandas gives NaN too)
    windows = np.lib.stride_tricks.sliding_window_view(values, length)
    step = max(1, _STD_CHUNK_VALUES // length)
    for start in range(0, len(windows), step):
        block = windows[start : start + step]
        shifted = block - block[:, :1]
        deviation = shifted - shifted.mean(axis=1, keepdims=True)
        variance = np.einsum("ij,ij->i", deviation, deviation) / (length - 1)
        result[start + length - 1 : start + length - 1 + len(block)] = np.sqrt(variance)
    return result


def ewm(df: pd.DataFrame, series: pd.Series, **kwargs: float | bool | int) -> pd.Series:
    """Exponential moving average of ``series`` inside each stock (pandas ewm arguments)."""
    grouped = series.astype(float).groupby(stock_keys(df), sort=False).ewm(**kwargs)
    return in_table_order(df, grouped.mean())


def shift(df: pd.DataFrame, series: pd.Series, periods: int) -> pd.Series:
    """``series`` moved down ``periods`` rows inside each stock (the first rows are NaN)."""
    position = row_in_stock(df) if periods > 0 else None
    if position is None:
        return series.groupby(stock_keys(df), sort=False).shift(periods)
    # Fast path: shift the whole column, then blank the rows that came from the previous stock.
    moved = series.reset_index(drop=True).shift(periods)
    moved = moved.mask(pd.Series(position < periods))
    moved.index = series.index
    return moved
