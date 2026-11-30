"""
Adjusted prices, computed from raw prices and the applied events (nothing is stored).
=====================================================================================
Raw prices (``daily_prices.open/high/low/close/volume``) are what NSE published and are never
changed. The events that move a price (``adj_factors``: splits, bonuses, consolidations, rights
issues, owner overrides) are the only other input. The adjusted price is a pure function of the
two, so it is worked out when it is needed (when the indicator cache is built) and not kept in
a column that goes stale with every new event.

Rule (backward adjustment): a price is multiplied by the factor of every event that happens
AFTER its date, and volume is divided by it. A 2:1 split (factor 0.5) on June 1 halves every
price before June 1 and doubles their volume. Today's price is therefore the same raw and
adjusted. Dividends are not adjusted (like NSE's own 52-week file).
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

import numpy as np
import pandas as pd

PRICE_COLUMNS = ("open", "high", "low", "close")
PRICE_DECIMALS = 4  # the precision the old adj_* columns had


def cumulative_factors(dates: Sequence[date], events_df: pd.DataFrame) -> np.ndarray:
    """The backward adjustment factor for each date of one symbol's price history.

    A price is multiplied by the factor of every event that happens AFTER its date
    (a 2:1 split on June 1 halves every price before June 1). Events are applied oldest
    first, so the multiplication order is always the same.
    """
    price_dates = pd.to_datetime(pd.Series(dates)).reset_index(drop=True).to_numpy()
    factors = np.ones(len(price_dates), dtype=np.float64)
    if events_df.empty:
        return factors

    material = events_df[events_df["ratio_kind"] == "material"].copy()
    material["date"] = pd.to_datetime(material["date"])
    for event in material.sort_values("date").itertuples():
        factors[price_dates < event.date.to_datetime64()] *= float(event.factor)
    return factors


def adjusted_prices(prices: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """A copy of ``prices`` with open, high, low, close and volume adjusted for ``events``.

    ``prices`` needs ``symbol, date, open, high, low, close, volume`` (raw values, any extra
    columns are kept). ``events`` needs ``symbol, date, factor, ratio_kind`` and may be empty.
    Prices are rounded to 4 decimals and volume to whole shares, as the stored columns were.
    A missing volume stays missing. Symbols without events are returned unchanged.
    """
    result = prices.copy()
    if events.empty or prices.empty:
        return result

    for symbol in result["symbol"].unique():
        symbol_events = events[events["symbol"] == symbol]
        if symbol_events.empty:
            continue
        rows = result["symbol"] == symbol
        factor = cumulative_factors(result.loc[rows, "date"].tolist(), symbol_events)
        for column in PRICE_COLUMNS:
            raw = result.loc[rows, column].to_numpy(dtype=float)
            result.loc[rows, column] = np.round(raw * factor, PRICE_DECIMALS)
        volume = result.loc[rows, "volume"].to_numpy(dtype=float)
        result.loc[rows, "volume"] = np.round(volume / np.where(factor != 0, factor, 1.0))
    return result
