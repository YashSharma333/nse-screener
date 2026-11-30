"""Unit tests for the corporate actions adjustment engine (src/etl/adjust.py)."""

from datetime import date, timedelta

import pandas as pd
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from src.db.models import AdjFactor, Base, DailyPrice
from src.etl.adjust import refresh_adjustment_events
from src.etl.adjusted_prices import cumulative_factors
from tests.official_actions import add_official_action, adjusted_frame


def test_cumulative_factors_ignore_event_order_no_events_and_non_material_rows():
    """Events given newest-first give the same answer; no events (or non-material) mean 1.0."""
    dates = [date(2024, 1, 1) + timedelta(days=i) for i in range(30)]
    shuffled = pd.DataFrame(
        [
            {"date": date(2024, 1, 21), "factor": 0.5, "ratio_kind": "material"},
            {"date": date(2024, 1, 11), "factor": 0.2, "ratio_kind": "material"},
        ]
    )
    result = cumulative_factors(dates, shuffled)
    assert abs(result[0] - 0.1) < 1e-12  # before both events
    assert abs(result[15] - 0.5) < 1e-12  # between them
    assert result[25] == 1.0  # after both
    # An event on the day itself does not apply to that day's price (it applies to older ones).
    assert abs(result[10] - 0.5) < 1e-12

    assert list(cumulative_factors(dates, pd.DataFrame())) == [1.0] * 30
    other = pd.DataFrame([{"date": date(2024, 1, 11), "factor": 0.5, "ratio_kind": "review"}])
    assert list(cumulative_factors(dates, other)) == [1.0] * 30


def test_cumulative_factors_two_events():
    """Two material splits: 1:2 on day 10 (factor 0.5) and 1:2 on day 20 (factor 0.5)."""
    dates = [date(2024, 1, 1) + timedelta(days=i) for i in range(30)]
    events_df = pd.DataFrame(
        [
            {"date": date(2024, 1, 11), "factor": 0.5, "ratio_kind": "material"},
            {"date": date(2024, 1, 21), "factor": 0.5, "ratio_kind": "material"},
        ]
    )
    cum_factors = cumulative_factors(dates, events_df)

    # Before both events (days 0..9): factor = 0.5 * 0.5 = 0.25
    assert abs(cum_factors[0] - 0.25) < 1e-4
    assert abs(cum_factors[9] - 0.25) < 1e-4

    # Between event 1 and event 2 (days 10..19): factor = 0.5
    assert abs(cum_factors[10] - 0.5) < 1e-4
    assert abs(cum_factors[19] - 0.5) < 1e-4

    # On or after event 2 (day 20 onward): factor = 1.0
    assert abs(cum_factors[20] - 1.0) < 1e-4
    assert abs(cum_factors[29] - 1.0) < 1e-4


def test_sqlite_events_refresh_and_stale_removal():
    """An official event gives adj_factors and adjusted prices; a stale stored event is removed."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    d1 = date(2024, 1, 1)
    d2 = date(2024, 1, 2)
    d3 = date(2024, 1, 3)

    with Session(engine) as session:
        # Pre-insert a stale event for RELIANCE on d1
        session.add(AdjFactor(symbol="RELIANCE", date=d1, factor=0.5, ratio_kind="material"))
        # The official list says RELIANCE had a 1:2 split with ex-date d2
        add_official_action(session, "RELIANCE", d2, factor=0.5)
        raw = {
            ("RELIANCE", d1): (2000.0, 10000),
            ("RELIANCE", d2): (1020.0, 20000),
            ("RELIANCE", d3): (1030.0, 15000),
            ("TCS", d1): (3500.0, 5000),
            ("TCS", d2): (3520.0, 6000),
        }
        for (symbol, day), (close, volume) in raw.items():
            session.add(
                DailyPrice(
                    symbol=symbol, date=day, open=close, high=close, low=close, close=close,
                    prev_close=close, volume=volume,
                )
            )  # fmt: skip
        session.commit()

        changed = refresh_adjustment_events(session=session)
        session.commit()
        assert changed == 2  # the stale event removed, the official event added

        # The stale event on d1 was removed and the official event on d2 was added
        stored_factors = session.scalars(select(AdjFactor).order_by(AdjFactor.date)).all()
        assert len(stored_factors) == 1
        assert stored_factors[0].symbol == "RELIANCE"
        assert stored_factors[0].date == d2
        assert float(stored_factors[0].factor) == 0.5

        adjusted = adjusted_frame(session).set_index(["symbol", "date"])
        assert adjusted.loc[("RELIANCE", d1), "close"] == 1000.0  # 2000 * 0.5
        assert adjusted.loc[("RELIANCE", d1), "volume"] == 20000  # 10000 / 0.5
        assert adjusted.loc[("RELIANCE", d2), "close"] == 1020.0  # Factor after event is 1.0
        assert adjusted.loc[("TCS", d1), "close"] == 3500.0  # no official event: unchanged

        # Idempotency: a second refresh changes nothing
        assert refresh_adjustment_events(session=session) == 0
