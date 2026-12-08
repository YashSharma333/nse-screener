"""The stock inspector component (kept for the future condition-builder page, roadmap P11)."""

from __future__ import annotations

import numpy as np
import pandas as pd

from ui.components import stock_inspector
from ui.components.stock_inspector import add_derived_columns


def test_derived_columns_compare_today_with_yesterdays_values() -> None:
    """% from the 52-week high uses the PRIOR-day high; the volume multiple the prior average."""
    table = pd.DataFrame(
        {
            "close": [110.0, 90.0],
            "volume": [3000.0, 500.0],
            "window_high_252_max_ago1": [100.0, 100.0],
            "sma_volume_20_ago1": [1000.0, 0.0],
        }
    )

    result = add_derived_columns(table)

    assert list(result["pct_from_52w_high"]) == [10.0, -10.0]
    assert result["vol_multiple"].iloc[0] == 3.0
    assert np.isnan(result["vol_multiple"].iloc[1])  # a 0 average is unknown, never infinity
    assert "pct_from_52w_high" not in table.columns  # the input table is left alone


def test_derived_columns_are_skipped_when_their_inputs_are_missing() -> None:
    table = pd.DataFrame({"close": [1.0], "volume": [1.0]})

    assert list(add_derived_columns(table).columns) == ["close", "volume"]


def test_stock_inspector_renders_candlestick() -> None:
    rows = [
        {
            "symbol": "TEST",
            "date": day,
            "open": o,
            "high": o + 5,
            "low": o - 5,
            "close": o + 2,
            "volume": v,
            "ema_close_20": 100.0,
            "sma_close_50": 98.0,
            "sma_close_200": 90.0,
            "sma_volume_20": 8000,
            "rsi_close_14": 55.0,
            "window_high_252_max_ago1": 110.0,
        }
        for day, o, v in (("2024-01-01", 100.0, 10000), ("2024-01-02", 102.0, 15000))
    ]
    stock_inspector.render_stock_inspector(pd.DataFrame(rows), default_symbol="TEST")
