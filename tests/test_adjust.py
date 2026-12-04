"""refresh_adjustment_events and build_events (src/etl/adjust.py): NSE's official actions become
the stored ``adj_factors`` events.

The official ``corporate_actions`` table gives exact factors. ``build_events`` keeps the ones that
fall inside the stored price history, ``refresh_adjustment_events`` stores them (and only changes
the table when the events change, because a change makes the indicator cache rebuild) and
``adjusted_prices`` turns them into adjusted prices. Real cases: COCHINSHIP 2:1 (the price jump
said 0.6), PREMEXPLN 5:1 (the price jump missed it), IDEA 2020 (a real crash, no official action).
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from config import settings
from src.db.models import AdjFactor, Base, CorporateAction, DailyPrice, SymbolChange
from src.etl.adjust import (
    CorporateActionsMissingError,
    build_events,
    propose_demerger_factors,
    read_official_events,
    refresh_adjustment_events,
    write_adjustment_reports,
)
from tests.official_actions import (
    add_official_action,
    add_placeholder_action,
    add_prices,
    add_rights_action,
    adjusted_closes,
    adjusted_frame,
)


@pytest.fixture
def session():
    """Isolated in-memory SQLite database."""
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db


def _official(rows: list[tuple[str, date, float]]) -> pd.DataFrame:
    return pd.DataFrame(
        [{"symbol": s, "date": d, "factor": f, "kinds": "SPLIT", "n_parts": 1} for s, d, f in rows]
    )


def _prices(symbol: str, days: list[date]) -> pd.DataFrame:
    return pd.DataFrame({"symbol": symbol, "date": days, "close": 100.0})


def stored(session: Session) -> list[tuple[str, date, float]]:
    rows = session.scalars(select(AdjFactor).order_by(AdjFactor.symbol, AdjFactor.date)).all()
    return [(r.symbol, r.date, float(r.factor)) for r in rows]


def seed_split(session: Session, factor: float = 0.5) -> date:
    days = add_prices(session, "SPLITCO", [200.0, 200.0, 100.0], start=date(2024, 5, 1))
    add_official_action(session, "SPLITCO", days[2], factor=factor)
    return days[2]


# --- build_events: which official events fall inside the price history ---


def test_official_event_inside_history_is_kept_with_its_exact_factor():
    prices = _prices("COCHINSHIP", [date(2024, 1, 9), date(2024, 1, 10), date(2024, 1, 11)])
    events = build_events(_official([("COCHINSHIP", date(2024, 1, 10), 0.5)]), prices)
    assert len(events) == 1
    row = events.iloc[0]
    assert (row["factor"], row["source"]) == (0.5, "official")


def test_future_ex_date_is_not_applied_yet():
    """The table runs into the future; adjusting for an event that has not happened is wrong."""
    prices = _prices("ABC", [date(2024, 1, 9), date(2024, 1, 10)])
    assert build_events(_official([("ABC", date(2024, 2, 1), 0.5)]), prices).empty


def test_event_before_the_first_stored_price_is_skipped():
    prices = _prices("ABC", [date(2024, 1, 9), date(2024, 1, 10)])
    assert build_events(_official([("ABC", date(2024, 1, 9), 0.5)]), prices).empty
    assert build_events(_official([("ABC", date(2023, 5, 1), 0.5)]), prices).empty


def test_event_on_a_day_without_a_price_row_still_applies():
    """A halted stock has no row on the ex-date, but later prices are at the new level."""
    prices = _prices("ABC", [date(2024, 1, 9), date(2024, 1, 12)])
    assert len(build_events(_official([("ABC", date(2024, 1, 10), 0.5)]), prices)) == 1


def test_symbol_without_prices_is_skipped():
    prices = _prices("ABC", [date(2024, 1, 9), date(2024, 1, 10)])
    assert build_events(_official([("OTHER", date(2024, 1, 10), 0.5)]), prices).empty


def test_an_empty_corporate_actions_table_stops_with_a_clear_message(session):
    """Without NSE's list nothing can be adjusted: stop, say why and name the command to run."""
    with pytest.raises(CorporateActionsMissingError, match="corporate_actions table is empty"):
        read_official_events(session)
    with pytest.raises(CorporateActionsMissingError, match="--download-corporate-actions"):
        read_official_events(session)
    add_prices(session, "ABC", [100.0, 100.0])
    with pytest.raises(CorporateActionsMissingError):
        refresh_adjustment_events(session=session)


# --- refresh_adjustment_events: the stored events and the adjusted prices they give ---


def test_sqlite_events_refresh_and_stale_removal():
    """An official event gives adj_factors and adjusted prices; a stale stored event is removed."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    d1 = date(2024, 1, 1)
    d2 = date(2024, 1, 2)
    d3 = date(2024, 1, 3)

    with Session(engine) as session:
        # Pre-insert a stale event for RELIANCE on d1
        session.add(AdjFactor(symbol="RELIANCE", date=d1, factor=0.5))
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


def test_rebuild_uses_the_official_factor_not_the_price_jump(session):
    """COCHINSHIP: official 2:1 (0.5) while the price only fell to 0.6 of the day before."""
    add_official_action(session, "COCHINSHIP", date(2024, 1, 3), factor=0.5)
    add_prices(session, "COCHINSHIP", [1000.0, 1000.0, 600.0, 610.0])
    session.commit()

    refresh_adjustment_events(session=session)
    session.commit()

    assert adjusted_closes(session) == [500.0, 500.0, 600.0, 610.0]
    assert float(session.scalars(select(AdjFactor)).one().factor) == 0.5


def test_rebuild_applies_a_split_that_prices_alone_would_miss(session):
    """PREMEXPLN: 5:1 split on a day when the price also rose, so no clean ratio shows."""
    add_official_action(session, "PREMEXPLN", date(2024, 1, 3), factor=0.2)
    add_prices(session, "PREMEXPLN", [500.0, 510.0, 130.0, 132.0])
    session.commit()

    refresh_adjustment_events(session=session)
    session.commit()

    assert adjusted_closes(session) == [100.0, 102.0, 130.0, 132.0]


def test_same_day_split_and_bonus_are_multiplied_once(session):
    """AHCL: bonus 1:1 (0.5) and split 5:1 (0.2) on one ex-date make a single factor of 0.1."""
    add_official_action(session, "AHCL", date(2024, 1, 3), factor=0.5, action_type="BONUS")
    add_official_action(session, "AHCL", date(2024, 1, 3), 0.2, action_type="SPLIT", part_no=1)
    add_prices(session, "AHCL", [1000.0, 1000.0, 100.0, 101.0])
    session.commit()

    refresh_adjustment_events(session=session)
    session.commit()

    assert float(session.scalars(select(AdjFactor)).one().factor) == pytest.approx(0.1)
    assert adjusted_closes(session)[0] == pytest.approx(100.0)


def test_a_crash_without_an_official_action_is_not_adjusted(session):
    """IDEA 2020: the price fell by half, but it was a real crash. No event, no adjustment."""
    add_placeholder_action(session)
    add_prices(session, "IDEA", [10.0, 10.0, 5.0, 5.1])
    session.commit()

    refresh_adjustment_events(session=session)
    session.commit()

    assert session.scalars(select(AdjFactor)).all() == []
    assert adjusted_closes(session) == [10.0, 10.0, 5.0, 5.1]


def test_rebuild_does_not_store_future_events(session):
    """The official table runs into the future; an event that has not happened changes nothing."""
    add_official_action(session, "ABC", date(2030, 1, 1), factor=0.5)
    add_prices(session, "ABC", [100.0, 101.0, 102.0])
    session.commit()

    assert refresh_adjustment_events(session=session) == 0
    session.commit()

    assert session.scalars(select(AdjFactor)).all() == []
    assert adjusted_closes(session)[0] == 100.0


def test_an_official_event_inside_the_price_history_is_stored(session: Session) -> None:
    ex_date = seed_split(session)

    changed = refresh_adjustment_events(session=session)

    assert changed == 1
    assert stored(session) == [("SPLITCO", ex_date, 0.5)]


def test_a_second_refresh_changes_nothing_and_keeps_detected_at(session: Session) -> None:
    seed_split(session)
    refresh_adjustment_events(session=session)
    first = session.scalars(select(AdjFactor)).one().detected_at

    changed = refresh_adjustment_events(session=session)

    assert changed == 0
    assert session.scalars(select(AdjFactor)).one().detected_at == first


def test_a_changed_factor_is_updated_and_a_vanished_event_is_removed(session: Session) -> None:
    ex_date = seed_split(session)
    refresh_adjustment_events(session=session)

    session.scalars(select(CorporateAction)).one().price_factor = 0.25
    session.flush()
    assert refresh_adjustment_events(session=session) == 1
    assert stored(session) == [("SPLITCO", ex_date, 0.25)]

    add_placeholder_action(session)  # the table must not be empty (that is an error by design)
    session.delete(
        session.scalars(select(CorporateAction).where(CorporateAction.symbol == "SPLITCO")).one()
    )
    session.flush()
    assert refresh_adjustment_events(session=session) == 1
    assert stored(session) == []


def test_the_review_reports_are_written_on_request(session: Session) -> None:
    seed_split(session)

    write_adjustment_reports(session=session)

    assert (settings.REPORTS_DIR / "adj_events_review.csv").exists()
    assert (settings.REPORTS_DIR / "adj_demerger_proposals.csv").exists()


def test_events_filtered_to_active_symbols(session: Session) -> None:
    """An event for a symbol that has no price history produces no factor in adj_factors."""
    # Stored prices exist only for RELIANCE
    add_prices(session, "RELIANCE", [100.0, 100.0, 50.0], start=date(2024, 1, 1))
    add_official_action(session, "RELIANCE", date(2024, 1, 3), factor=0.5)

    # Inactive/delisted symbol with no stored prices
    add_official_action(session, "DELISTED_XYZ", date(2024, 1, 2), factor=0.5)

    refresh_adjustment_events(session=session)

    # Only RELIANCE should have an entry in adj_factors
    factors = session.scalars(select(AdjFactor)).all()
    assert len(factors) == 1
    assert factors[0].symbol == "RELIANCE"
    assert factors[0].factor == 0.5


def test_event_under_former_name_applies_to_renamed_stock(session: Session) -> None:
    """An event filed under a former name (OLD) applies backwards across the renamed stock."""
    # Register rename in symbol_changes: OLD -> NEW on 2024-03-01
    session.add(
        SymbolChange(
            old_symbol="OLD",
            new_symbol="NEW",
            effective_date=date(2024, 3, 1),
            company="Test Company",
        )
    )
    session.flush()

    # Prices under OLD before rename: 2024-01-01 to 2024-01-03
    add_prices(session, "OLD", [200.0, 200.0, 100.0], start=date(2024, 1, 1))
    # Prices under NEW after rename: 2024-03-01 to 2024-03-03
    add_prices(session, "NEW", [100.0, 100.0, 100.0], start=date(2024, 3, 1))

    # Corporate action filed under OLD on 2024-01-03 (split 2:1 -> factor 0.5)
    add_official_action(session, "OLD", date(2024, 1, 3), factor=0.5)

    refresh_adjustment_events(session=session)

    # Rows before 2024-01-03 were 200.0 -> adjusted by 0.5 to 100.0; the row on 2024-01-03 was
    # 100.0 -> unadjusted (100.0)
    assert adjusted_closes(session, "OLD") == [100.0, 100.0, 100.0]


def _register_rename(session: Session) -> None:
    session.add(
        SymbolChange(
            old_symbol="OLD", new_symbol="NEW", effective_date=date(2024, 3, 1), company="Test"
        )
    )
    session.flush()


def test_event_between_two_names_of_a_renamed_stock_is_kept(session: Session) -> None:
    """OLD stopped on 3 Jan, NEW started on 1 Mar and NSE's ex-date is 1 Feb, inside no single
    name's history but inside the stock's. It was dropped as "before listing"; it must be kept,
    once, under the current name."""
    _register_rename(session)
    add_prices(session, "OLD", [300.0, 300.0, 100.0], start=date(2024, 1, 1))
    add_prices(session, "NEW", [100.0, 100.0], start=date(2024, 3, 1))
    add_official_action(session, "NEW", date(2024, 2, 1), factor=0.5)

    refresh_adjustment_events(session=session)

    assert stored(session) == [("NEW", date(2024, 2, 1), pytest.approx(0.5))]


def test_event_filed_under_the_new_name_is_stored_once_under_the_name_with_prices(
    session: Session,
) -> None:
    """INTEGRA -> ESSENTIA: the split is filed under the new name but its ex-day row is stored
    under the old one. One row, under the old name (the continuity check needs that row)."""
    _register_rename(session)
    days = add_prices(session, "OLD", [300.0, 300.0, 100.0], start=date(2024, 1, 1))
    add_prices(session, "NEW", [100.0, 100.0], start=date(2024, 3, 1))
    add_official_action(session, "NEW", days[2], factor=1 / 3)

    refresh_adjustment_events(session=session)

    assert stored(session) == [("OLD", days[2], pytest.approx(1 / 3))]


def test_event_after_a_renamed_stocks_last_row_is_still_skipped(session: Session) -> None:
    """Widening the history to the whole stock must not keep a future ex-date."""
    _register_rename(session)
    add_prices(session, "OLD", [100.0, 100.0], start=date(2024, 1, 1))
    add_prices(session, "NEW", [100.0, 100.0], start=date(2024, 3, 1))
    add_official_action(session, "NEW", date(2024, 6, 1), factor=0.5)

    refresh_adjustment_events(session=session)

    assert stored(session) == []


def test_split_factor_exact(session: Session) -> None:
    """10:2 split (factor 0.2) adjusts prices exactly without rounding distortion."""
    days = [date(2024, 5, 1) + timedelta(days=i) for i in range(3)]
    # Closes: 500, 500, 100 (split on day 3)
    for d, c in zip(days, [500.0, 500.0, 100.0], strict=True):
        session.add(
            DailyPrice(symbol="SPLITCO", date=d, open=c, high=c, low=c, close=c, volume=1000)
        )
    session.flush()

    add_official_action(session, "SPLITCO", days[2], factor=0.2)

    refresh_adjustment_events(session=session)

    assert adjusted_closes(session, "SPLITCO") == [100.0, 100.0, 100.0]


def test_raw_close_unchanged_after_rebuild(session: Session) -> None:
    """Raw OHLCV columns in daily_prices are strictly identical before and after rebuild."""
    add_prices(session, "SAFECO", [120.0, 125.0, 60.0], start=date(2024, 2, 1))
    add_official_action(session, "SAFECO", date(2024, 2, 3), factor=0.5)

    before = [
        (r.open, r.high, r.low, r.close, r.volume)
        for r in session.scalars(select(DailyPrice).order_by(DailyPrice.date)).all()
    ]

    refresh_adjustment_events(session=session)

    after = [
        (r.open, r.high, r.low, r.close, r.volume)
        for r in session.scalars(select(DailyPrice).order_by(DailyPrice.date)).all()
    ]

    assert before == after
    # But the adjusted close is not the raw close
    assert adjusted_closes(session) == [60.0, 62.5, 60.0]


def test_override_apply_and_ignore_still_win(session: Session, tmp_path: Path) -> None:
    """Owner overrides in adjustment_overrides.csv take final precedence."""
    add_prices(session, "OV_TEST", [100.0, 100.0, 50.0], start=date(2024, 1, 1))
    add_official_action(session, "OV_TEST", date(2024, 1, 3), factor=0.5)

    # 1. 'ignore' override cancels the official event
    overrides_file = tmp_path / "adjustment_overrides.csv"
    overrides_file.write_text(
        "symbol,date,action,factor,reason\nOV_TEST,2024-01-03,ignore,,owner canceled\n",
        encoding="utf-8",
    )
    refresh_adjustment_events(session=session, overrides_path=overrides_file)
    session.expire_all()

    # Unadjusted because ignored
    assert adjusted_closes(session)[0] == 100.0

    # 2. 'apply' override forces a specific factor (e.g. 0.2 instead of 0.5)
    overrides_file.write_text(
        "symbol,date,action,factor,reason\nOV_TEST,2024-01-03,apply,0.2,owner custom factor\n",
        encoding="utf-8",
    )
    refresh_adjustment_events(session=session, overrides_path=overrides_file)
    session.expire_all()
    assert adjusted_closes(session)[0] == 20.0
    assert stored(session) == [("OV_TEST", date(2024, 1, 3), 0.2)]


def test_rights_issue_lowers_earlier_adjusted_prices_like_nse(session: Session) -> None:
    """Rebuild applies the rights factor (0.92) to rows before the ex-date, not to the rest."""
    days = add_prices(session, "RIGHTCO", [100.0, 100.0, 90.0], start=date(2024, 5, 1))
    add_rights_action(session, "RIGHTCO", days[2], "Rights 1:4 @ Premium Rs 50/-")

    refresh_adjustment_events(session=session)

    closes = adjusted_closes(session)
    assert closes == pytest.approx([92.0, 92.0, 90.0])
    raw = [float(r.close) for r in session.scalars(select(DailyPrice).order_by(DailyPrice.date))]
    assert raw == [100.0, 100.0, 90.0]  # raw prices are never touched


def test_demerger_proposal_is_ex_day_open_over_the_last_close_before_it() -> None:
    """NSE gives no demerger ratio; the ex-day pre-open price shows what the parent kept.

    PARENT closes 300 on 2 Jan; the demerger ex-date is 3 Jan (no trading), the first ex-day is
    4 Jan, opening at 100: suggested factor 1/3. The 4 Jan close (90) and the later row are not
    used (no look-ahead past the ex-day open). A demerger where the open did not fall is left out.
    """
    prices = pd.DataFrame(
        {
            "symbol": ["PARENT"] * 3 + ["FLAT"] * 2,
            "date": [date(2024, 1, d) for d in (2, 4, 5, 2, 3)],
            "open": [290.0, 100.0, 80.0, 50.0, 51.0],
            "close": [300.0, 90.0, 85.0, 50.0, 52.0],
        }
    )
    review = pd.DataFrame(
        {
            "symbol": ["PARENT", "FLAT", "PARENT"],
            "date": [date(2024, 1, 3), date(2024, 1, 3), date(2024, 1, 3)],
            "action_type": ["DEMERGER", "DEMERGER", "RIGHTS"],
            "subject": ["Demerger", "Demerger", "Rights 1:5"],
        }
    )

    proposals = propose_demerger_factors(prices, review)

    assert proposals["symbol"].tolist() == ["PARENT"]
    row = proposals.iloc[0]
    assert row["ex_day"] == date(2024, 1, 4)
    assert row["prior_close"] == 300.0
    assert row["suggested_factor"] == pytest.approx(1 / 3)


def test_demerger_proposals_are_empty_without_demergers() -> None:
    prices = pd.DataFrame(
        {"symbol": ["A"], "date": [date(2024, 1, 2)], "open": [1.0], "close": [1.0]}
    )
    review = pd.DataFrame(columns=["symbol", "date", "action_type", "subject"])
    assert propose_demerger_factors(prices, review).empty
