"""Continuity check: after an event's factor is applied the ex-day move must look normal.

A split that halves the price should leave the ADJUSTED price flat across the ex-date. If the
adjusted price still jumps (a wrong factor, a rights issue that did not move the price, a bonus
that never happened) the event is listed for a look. Report only: nothing is changed. It needs no
NSE data, so it works for all ten years.
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from config import settings
from src.db.models import AdjFactor, Base, DailyPrice
from src.etl.continuity import (
    _events_and_prices,
    continuity_by_series,
    continuity_suspects,
    ex_day_moves,
    find_discontinuities,
    write_continuity_report,
)
from tests.official_actions import add_prices


def prices(symbol: str, closes: list[float], start: date = date(2024, 5, 1)) -> pd.DataFrame:
    days = pd.date_range(start, periods=len(closes)).date
    return pd.DataFrame({"symbol": symbol, "date": days, "close": closes})


def events(rows: list[tuple[str, date, float]]) -> pd.DataFrame:
    return pd.DataFrame([{"symbol": s, "date": d, "factor": f} for s, d, f in rows])


def test_a_clean_split_leaves_the_adjusted_price_flat() -> None:
    frame = prices("SPLITCO", [200.0, 200.0, 100.0, 101.0])  # 2:1 split on the third day

    moves = ex_day_moves(frame, events([("SPLITCO", date(2024, 5, 3), 0.5)]))

    assert moves["adjusted_return"].iloc[0] == pytest.approx(0.0)
    assert find_discontinuities(moves).empty


def test_a_wrong_factor_leaves_a_jump_that_is_listed() -> None:
    frame = prices("WRONG", [200.0, 200.0, 100.0])

    moves = ex_day_moves(frame, events([("WRONG", date(2024, 5, 3), 0.25)]))  # should be 0.5

    flagged = find_discontinuities(moves)
    assert flagged["symbol"].tolist() == ["WRONG"]
    assert flagged["adjusted_return"].iloc[0] == pytest.approx(1.0)  # +100%


def test_a_twenty_percent_circuit_after_a_split_is_a_normal_day() -> None:
    frame = prices("CIRCUIT", [200.0, 200.0, 120.0])  # split 0.5 then +20% upper circuit

    moves = ex_day_moves(frame, events([("CIRCUIT", date(2024, 5, 3), 0.5)]))

    assert moves["adjusted_return"].iloc[0] == pytest.approx(0.2)
    assert find_discontinuities(moves).empty


def test_the_first_trading_day_on_or_after_the_event_date_is_used() -> None:
    days = [date(2024, 5, 1), date(2024, 5, 2), date(2024, 5, 6)]  # event on a Saturday (4 May)
    frame = pd.DataFrame({"symbol": "GAPPY", "date": days, "close": [200.0, 200.0, 100.0]})

    moves = ex_day_moves(frame, events([("GAPPY", date(2024, 5, 4), 0.5)]))

    assert moves["date"].iloc[0] == date(2024, 5, 6)
    assert moves["adjusted_return"].iloc[0] == pytest.approx(0.0)


def test_events_without_a_price_before_or_after_are_skipped() -> None:
    frame = prices("ONLY", [100.0, 100.0])

    moves = ex_day_moves(
        frame, events([("ONLY", date(2024, 5, 1), 0.5), ("ONLY", date(2030, 1, 1), 0.5)])
    )

    assert moves.empty  # no prior close for the first day; no price at all after 2030


def test_the_threshold_comes_from_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    frame = prices("EDGE", [200.0, 200.0, 120.0])
    moves = ex_day_moves(frame, events([("EDGE", date(2024, 5, 3), 0.5)]))
    monkeypatch.setattr(settings, "CONTINUITY_MAX_MOVE", 0.1)

    assert len(find_discontinuities(moves)) == 1


def test_the_report_is_written_from_the_database_and_lists_only_the_odd_events() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        good = add_prices(session, "GOOD", [200.0, 200.0, 100.0], start=date(2024, 5, 1))
        bad = add_prices(session, "BAD", [200.0, 200.0, 100.0], start=date(2024, 5, 1))
        session.add(AdjFactor(symbol="GOOD", date=good[2], factor=0.5))
        session.add(AdjFactor(symbol="BAD", date=bad[2], factor=0.9))
        session.flush()

        count = write_continuity_report(session)

    assert count == 1
    report = pd.read_csv(settings.REPORTS_DIR / "adj_continuity.csv")
    assert report["symbol"].tolist() == ["BAD"]


# --- The database read covers only the rows around each event ---------------------------------


def _add_rows(session: Session, symbol: str, days: list[date], series: str = "EQ") -> None:
    """One stored row per day, with a close that differs each day (so a wrong row shows)."""
    for i, day in enumerate(days):
        close = 100.0 + 7 * i + (len(symbol) % 5)
        session.add(
            DailyPrice(
                symbol=symbol,
                date=day,
                series=series,
                open=close,
                high=close,
                low=close,
                close=close,
                prev_close=close,
                volume=1000,
            )
        )


def _full_history_answer(session: Session) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The answer computed the old way, from every stored row, as the reference."""
    events = pd.DataFrame(
        session.execute(select(AdjFactor.symbol, AdjFactor.date, AdjFactor.factor)).all(),
        columns=["symbol", "date", "factor"],
    )
    events["factor"] = events["factor"].astype(float)
    prices = pd.DataFrame(
        session.execute(
            select(DailyPrice.symbol, DailyPrice.date, DailyPrice.close, DailyPrice.series)
        ).all(),
        columns=["symbol", "date", "close", "series"],
    )
    prices["close"] = prices["close"].astype(float)
    return events, prices


def _business_days(start: date, count: int) -> list[date]:
    return [d.date() for d in pd.bdate_range(start, periods=count)]


@pytest.fixture
def stored(monkeypatch: pytest.MonkeyPatch) -> Session:
    """Stocks that test every way the read could miss a row the check needs."""
    monkeypatch.setattr(settings, "CONTINUITY_MAX_MOVE", 0.01)  # flag most events: compares more
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = Session(engine)
    # Many events on one stock, some close together (overlapping windows), plus a weekend event.
    busy = _business_days(date(2023, 1, 2), 400)
    _add_rows(session, "BUSY", busy)
    for i, day in enumerate([busy[20], busy[23], busy[60], busy[200], busy[399]]):
        session.add(AdjFactor(symbol="BUSY", date=day, factor=0.5 + i / 10))
    session.add(AdjFactor(symbol="BUSY", date=date(2023, 6, 3), factor=0.8))  # a Saturday
    # A long suspension: the previous row is 200 days before the ex-day, beyond the window,
    # and an earlier event's window holds an older row that must NOT be used as the previous one.
    early = _business_days(date(2022, 1, 3), 40)
    late = _business_days(date(2022, 10, 3), 30)
    _add_rows(session, "SUSP", early + late, series="BE")
    session.add(AdjFactor(symbol="SUSP", date=early[10], factor=0.5))
    session.add(AdjFactor(symbol="SUSP", date=late[0], factor=0.25))
    # An event on the first trading day (no previous row) and one with no row after it.
    first = _business_days(date(2024, 3, 1), 15)
    _add_rows(session, "FIRST", first, series="SM")
    session.add(AdjFactor(symbol="FIRST", date=first[0], factor=0.5))
    session.add(AdjFactor(symbol="FIRST", date=date(2025, 1, 1), factor=0.5))
    # A stock without events must not be read at all.
    _add_rows(session, "NOEVENT", _business_days(date(2023, 1, 2), 300))
    session.flush()
    yield session
    session.close()


@pytest.mark.parametrize("per_query", [1, 2, 200])
def test_the_read_around_events_gives_the_same_answer_as_the_whole_history(
    stored: Session, monkeypatch: pytest.MonkeyPatch, per_query: int
) -> None:
    monkeypatch.setattr(settings, "CONTINUITY_EVENTS_PER_QUERY", per_query)
    events, prices = _full_history_answer(stored)
    expected_moves = ex_day_moves(prices, events)

    flagged, checked = continuity_suspects(stored)

    assert checked == len(events)
    pd.testing.assert_frame_equal(flagged, find_discontinuities(expected_moves))
    assert len(expected_moves) == 8  # all 6 BUSY and both SUSP events; FIRST has none
    assert sorted(expected_moves["symbol"].unique()) == ["BUSY", "SUSP"]


def test_the_per_series_table_is_the_same_as_from_the_whole_history(stored: Session) -> None:
    events, prices = _full_history_answer(stored)
    moves = ex_day_moves(prices, events)
    ex_rows = prices[["symbol", "date", "series"]].rename(columns={"date": "ex_date"})
    moves = moves.merge(ex_rows, left_on=["symbol", "date"], right_on=["symbol", "ex_date"])
    moves["flagged"] = moves["adjusted_return"].abs() > settings.CONTINUITY_MAX_MOVE
    expected = moves.groupby("series").agg(events=("flagged", "size"), flagged=("flagged", "sum"))
    expected["pass_pct"] = (100 * (1 - expected["flagged"] / expected["events"])).round(1)

    pd.testing.assert_frame_equal(continuity_by_series(stored), expected.reset_index())


def test_a_suspended_stock_uses_its_real_previous_row_not_one_from_another_window(
    stored: Session,
) -> None:
    flagged, _ = continuity_suspects(stored)
    susp = flagged[flagged["symbol"] == "SUSP"]
    late_ex_day = _business_days(date(2022, 10, 3), 1)[0]
    early_last = _business_days(date(2022, 1, 3), 40)[-1]
    row = susp[susp["date"] == late_ex_day].iloc[0]
    # The previous stored row is the last day before the suspension (close 100 + 7 * 39 + 4).
    assert early_last < late_ex_day
    assert row["prior_close"] == 100.0 + 7 * 39 + 4


def test_only_the_rows_around_events_are_read(stored: Session) -> None:
    _, everything = _full_history_answer(stored)

    _, read = _events_and_prices(stored)

    assert "NOEVENT" not in set(read["symbol"])
    assert len(read) < len(everything) / 4


def test_the_window_comes_from_settings(stored: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    _, wide = _events_and_prices(stored)
    monkeypatch.setattr(settings, "CONTINUITY_LOOKBACK_DAYS", 3)

    _, narrow = _events_and_prices(stored)

    assert len(narrow) < len(wide)
    assert continuity_suspects(stored)[0].equals(
        find_discontinuities(ex_day_moves(*reversed(_full_history_answer(stored))))
    )


def test_no_events_reads_no_prices() -> None:
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        _add_rows(session, "ONLY", _business_days(date(2024, 1, 1), 10))
        session.flush()

        events, prices = _events_and_prices(session)

    assert events.empty and prices.empty
    assert list(prices.columns) == ["symbol", "date", "close", "series"]
