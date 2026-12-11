"""One stock's detail from its cached history: bars, indicator lines and the latest facts.

Pure logic with no UI and no web code: the Streamlit page and the API both use the same
indicator specs, so both show the same numbers. It reads nothing itself; the caller loads the
frame with ``cache_reader.load_with_indicators(DETAIL_INDICATORS, symbols=[symbol])``.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from config import settings
from src.common.numbers import finite_number
from src.computation.indicators.resolver import ind

# The latest values the stock detail shows; all of them are saved in the cache.
SMA_50 = ind("sma", length=50)
SMA_200 = ind("sma", length=200)
EMA_20 = ind("ema", length=20)
RSI_14 = ind("rsi", length=14)
HIGH_252 = ind("window", source="high", length=252, stat="max", days_ago=1)
LOW_252 = ind("window", source="low", length=252, stat="min", days_ago=1)
VOLUME_AVERAGE_20 = ind("sma", source="volume", length=20)
DETAIL_INDICATORS = (SMA_50, SMA_200, EMA_20, RSI_14, HIGH_252, LOW_252, VOLUME_AVERAGE_20)

__all__ = [
    "DETAIL_INDICATORS",
    "EMA_20",
    "HIGH_252",
    "LOW_252",
    "RSI_14",
    "SMA_50",
    "SMA_200",
    "VOLUME_AVERAGE_20",
    "build_stock_detail",
]

_BAR_COLUMNS = ("open", "high", "low", "close", "volume")
# The lines drawn over the price chart: name in the answer -> spec.
_LINES = {"sma_50": SMA_50, "sma_200": SMA_200, "ema_20": EMA_20}


def _column(history: pd.DataFrame, name: str) -> list[float | None]:
    """One column as plain floats, ``None`` where the value is not defined."""
    if name not in history.columns:
        return [None] * len(history)
    return [finite_number(value) for value in history[name]]


def _change_1d(history: pd.DataFrame) -> float | None:
    """The newest close against the one before it, in percent."""
    if len(history) < 2:
        return None
    close, previous = (
        finite_number(history["close"].iloc[-1]),
        finite_number(history["close"].iloc[-2]),
    )
    if close is None or not previous:
        return None
    return (close / previous - 1.0) * 100.0


def build_stock_detail(history: pd.DataFrame, bars_max: int) -> dict[str, Any] | None:
    """Plain, JSON-safe detail of the newest ``bars_max`` days of one stock; None if no rows.

    ``bars`` run oldest first; every list in ``indicators`` has one value per bar.
    """
    if history.empty:
        return None
    history = history.sort_values("date", kind="stable").tail(bars_max).reset_index(drop=True)
    last = history.iloc[-1]
    market_cap = finite_number(last.get("market_cap"))
    dates = [str(day) for day in history["date"]]
    columns = {name: _column(history, name) for name in _BAR_COLUMNS}
    return {
        "series": str(last.get("series", "")),
        "bars": [
            {"date": day, **{name: columns[name][i] for name in _BAR_COLUMNS}}
            for i, day in enumerate(dates)
        ],
        "indicators": {name: _column(history, spec.column) for name, spec in _LINES.items()},
        "facts": {
            "high_52w": finite_number(last.get(HIGH_252.column)),
            "low_52w": finite_number(last.get(LOW_252.column)),
            "market_cap_crore": (
                None if market_cap is None else market_cap / settings.RUPEES_PER_CRORE
            ),
            "avg_volume_20": finite_number(last.get(VOLUME_AVERAGE_20.column)),
            "rsi_14": finite_number(last.get(RSI_14.column)),
            "change_1d": _change_1d(history),
        },
    }
