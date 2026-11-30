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
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from config import settings
from src.db.models import AdjFactor, Base
from src.etl.continuity import ex_day_moves, find_discontinuities, write_continuity_report
from tests.official_actions import add_prices


def prices(symbol: str, closes: list[float], start: date = date(2024, 5, 1)) -> pd.DataFrame:
    days = pd.date_range(start, periods=len(closes)).date
    return pd.DataFrame({"symbol": symbol, "date": days, "close": closes})


def events(rows: list[tuple[str, date, float]]) -> pd.DataFrame:
    return pd.DataFrame(
        [{"symbol": s, "date": d, "factor": f, "ratio_kind": "material"} for s, d, f in rows]
    )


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
        session.add(AdjFactor(symbol="GOOD", date=good[2], factor=0.5, ratio_kind="material"))
        session.add(AdjFactor(symbol="BAD", date=bad[2], factor=0.9, ratio_kind="material"))
        session.flush()

        count = write_continuity_report(session)

    assert count == 1
    report = pd.read_csv(settings.REPORTS_DIR / "adj_continuity.csv")
    assert report["symbol"].tolist() == ["BAD"]
