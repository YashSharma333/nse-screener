"""adjusted_prices: raw prices times the factors of LATER events, computed, never stored.

Same rule the stored adj_* columns used (a 2:1 split on June 1 halves every price before June 1,
volume doubles), now a plain function of raw prices and the applied events.
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd
import pytest

from src.etl.adjusted_prices import adjusted_prices, cumulative_factors


def prices(symbol: str, closes: list[float], start: date = date(2024, 5, 1)) -> pd.DataFrame:
    days = pd.date_range(start, periods=len(closes)).date
    return pd.DataFrame(
        {
            "symbol": symbol,
            "date": days,
            "open": closes,
            "high": [c * 1.1 for c in closes],
            "low": [c * 0.9 for c in closes],
            "close": closes,
            "volume": [1000.0] * len(closes),
        }
    )


def events(rows: list[tuple[str, date, float]], kind: str = "material") -> pd.DataFrame:
    return pd.DataFrame(
        [{"symbol": s, "date": d, "factor": f, "ratio_kind": kind} for s, d, f in rows]
    )


def test_an_event_scales_only_rows_before_its_date_and_volume_goes_the_other_way() -> None:
    frame = prices("SPLITCO", [200.0, 200.0, 100.0])  # 2:1 split on the third day
    result = adjusted_prices(frame, events([("SPLITCO", date(2024, 5, 3), 0.5)]))

    assert result["close"].tolist() == [100.0, 100.0, 100.0]
    assert result["open"].tolist() == [100.0, 100.0, 100.0]
    assert result["high"].tolist() == pytest.approx([110.0, 110.0, 110.0])
    assert result["volume"].tolist() == [2000.0, 2000.0, 1000.0]  # more shares after a split


def test_two_events_multiply_for_the_oldest_rows() -> None:
    frame = prices("TWICE", [400.0, 200.0, 100.0, 100.0])
    ev = events([("TWICE", date(2024, 5, 2), 0.5), ("TWICE", date(2024, 5, 3), 0.5)])

    assert adjusted_prices(frame, ev)["close"].tolist() == [100.0, 100.0, 100.0, 100.0]


def test_a_symbol_without_events_is_unchanged_and_other_symbols_events_do_not_leak() -> None:
    frame = pd.concat([prices("PLAIN", [50.0, 51.0]), prices("SPLITCO", [200.0, 100.0])])
    result = adjusted_prices(frame, events([("SPLITCO", date(2024, 5, 2), 0.5)]))

    assert result[result.symbol == "PLAIN"]["close"].tolist() == [50.0, 51.0]
    assert result[result.symbol == "SPLITCO"]["close"].tolist() == [100.0, 100.0]


def test_only_material_events_adjust_prices() -> None:
    frame = prices("MINOR", [100.0, 100.0])
    result = adjusted_prices(frame, events([("MINOR", date(2024, 5, 2), 0.5)], kind="minor"))

    assert result["close"].tolist() == [100.0, 100.0]


def test_values_are_rounded_to_four_decimals_and_volume_to_whole_shares() -> None:
    frame = prices("ODD", [100.0, 100.0])
    frame["volume"] = [1001.0, 1001.0]
    result = adjusted_prices(frame, events([("ODD", date(2024, 5, 2), 0.81818182)]))

    assert result["close"].iloc[0] == 81.8182  # 100 x 0.81818182, 4 decimals as the DB columns
    assert result["volume"].iloc[0] == round(1001 / 0.81818182)  # a whole number of shares
    assert result["close"].iloc[1] == 100.0


def test_the_input_is_not_modified_and_a_missing_volume_stays_missing() -> None:
    frame = prices("GAP", [100.0, 100.0])
    frame["volume"] = [np.nan, 1000.0]
    before = frame.copy()

    result = adjusted_prices(frame, events([("GAP", date(2024, 5, 2), 0.5)]))

    pd.testing.assert_frame_equal(frame, before)
    assert np.isnan(result["volume"].iloc[0]) and result["volume"].iloc[1] == 1000.0


def test_no_events_at_all_returns_the_prices_as_they_are() -> None:
    frame = prices("ANY", [10.0, 11.0])

    assert adjusted_prices(frame, pd.DataFrame())["close"].tolist() == [10.0, 11.0]


def test_cumulative_factors_is_still_exported_for_the_adjustment_code() -> None:
    days = [date(2024, 5, 1), date(2024, 5, 2)]

    assert cumulative_factors(days, events([("X", date(2024, 5, 2), 0.5)])).tolist() == [0.5, 1.0]
