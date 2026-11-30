"""The trial run: "what would happen if I set this event to X?", before anything is recorded.

A proposal (stock, ex-date, action, ratio) is run through the checks we already use on real
data, without changing anything: the adjusted ex-day move must look like a normal day, and on
NSE's own extreme days (its 52-week file) our adjusted price must equal NSE's.
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from src.db.models import AdjFactor, Base, DailyPrice
from src.etl import override_trial
from tests.official_actions import add_prices

START = date(2026, 3, 2)
EX_DAY = date(2026, 3, 12)  # the 11th row: the price halves here
FILE_DATE = date(2026, 11, 27)


@pytest.fixture
def session():
    """Isolated in-memory SQLite database."""
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db


def real_split(session: Session, symbol: str = "SPLITX", with_event: bool = True) -> None:
    """Raw 100 for ten days, then 50: a real 1:2 split on ``EX_DAY``. The event is stored or not."""
    add_prices(session, symbol, [100.0] * 10 + [50.0] * 10, start=START)
    if with_event:
        session.add(AdjFactor(symbol=symbol, date=EX_DAY, factor=0.5, ratio_kind="material"))
    session.flush()


def nse_file(symbol: str = "SPLITX", price: float = 50.0) -> pd.DataFrame:
    """NSE's file says the high and the low were both ``price`` on the first day (adjusted)."""
    return pd.DataFrame(
        [
            {
                "symbol": symbol,
                "series": "EQ",
                "official_high": price,
                "official_low": price,
                "high_date": START,
                "low_date": START,
            }
        ]
    )


def run(session, action, factor=None, official=None, symbol="SPLITX"):
    return override_trial.trial_override(
        session, symbol, EX_DAY, action, factor, official=official, file_date=FILE_DATE
    )


def check(result: override_trial.TrialResult, name: str) -> override_trial.TrialCheck:
    return next(c for c in result.checks if c.name == name)


def test_the_right_ratio_passes_both_checks(session: Session) -> None:
    real_split(session, with_event=False)

    result = run(session, "apply", 0.5, official=nse_file())

    assert result.passed is True
    assert check(result, override_trial.CHECK_MOVE).ok is True
    nse = check(result, override_trial.CHECK_NSE)
    assert nse.ok is True and nse.before == "0 of 2 match" and nse.after == "2 of 2 match"


def test_a_wrong_ratio_fails_on_the_ex_day_move(session: Session) -> None:
    real_split(session)

    result = run(session, "apply", 0.25, official=nse_file())

    assert result.passed is False
    move = check(result, override_trial.CHECK_MOVE)
    assert move.ok is False and move.after == "+100.0%"  # 50 / (100 * 0.25) - 1
    assert move.before == "+0.0%"  # the stored event (0.5) was fine
    assert check(result, override_trial.CHECK_NSE).ok is False


def test_no_event_on_a_real_split_fails(session: Session) -> None:
    """Choosing 'no event' for a split that really happened leaves a -50% jump."""
    real_split(session)

    result = run(session, "ignore", official=nse_file())

    assert result.passed is False
    assert check(result, override_trial.CHECK_MOVE).after == "-50.0%"


def test_no_event_passes_when_the_price_never_jumped(session: Session) -> None:
    """A wrongly detected event: the price is flat, NSE shows the raw price, so 'no event' fits."""
    add_prices(session, "FLAT", [100.0] * 20, start=START)
    session.add(AdjFactor(symbol="FLAT", date=EX_DAY, factor=0.5, ratio_kind="material"))
    session.flush()

    result = run(session, "ignore", official=nse_file("FLAT", 100.0), symbol="FLAT")

    assert result.passed is True
    nse = check(result, override_trial.CHECK_NSE)
    assert nse.before == "0 of 2 match" and nse.after == "2 of 2 match"


def test_without_an_nse_file_only_the_move_decides(session: Session) -> None:
    real_split(session, with_event=False)

    result = run(session, "apply", 0.5, official=None)

    nse = check(result, override_trial.CHECK_NSE)
    assert nse.ok is None and "no NSE" in nse.after
    assert result.passed is True  # the move is fine and nothing disagrees


def test_nse_days_after_the_event_are_no_evidence(session: Session) -> None:
    """An NSE extreme day after the ex-date is the same before and after: not counted."""
    real_split(session)
    after_event = nse_file().assign(high_date=date(2026, 3, 15), low_date=date(2026, 3, 15))

    result = run(session, "apply", 0.5, official=after_event)

    assert check(result, override_trial.CHECK_NSE).ok is None


def test_a_date_without_a_price_row_is_refused(session: Session) -> None:
    real_split(session)

    with pytest.raises(ValueError, match="no price row"):
        override_trial.trial_override(session, "SPLITX", date(2025, 1, 1), "apply", 0.5)


def test_apply_needs_a_positive_ratio_and_ignore_needs_none(session: Session) -> None:
    real_split(session)

    with pytest.raises(ValueError, match="factor"):
        run(session, "apply", None)
    with pytest.raises(ValueError, match="factor"):
        run(session, "apply", -1.0)
    with pytest.raises(ValueError, match="action"):
        run(session, "bonus", 0.5)


def test_the_trial_changes_nothing(session: Session) -> None:
    real_split(session)
    before = (
        session.query(AdjFactor).count(),
        float(session.query(DailyPrice).filter_by(symbol="SPLITX").first().close),
    )

    run(session, "apply", 0.25, official=nse_file())

    after = (
        session.query(AdjFactor).count(),
        float(session.query(DailyPrice).filter_by(symbol="SPLITX").first().close),
    )
    assert before == after
    assert [f.factor for f in session.query(AdjFactor).all()] == [0.5]


def test_ratio_to_factor_covers_split_bonus_and_consolidation() -> None:
    """The review screen asks for a ratio; the override file stores the factor."""
    assert override_trial.ratio_to_factor("split", 1, 5) == pytest.approx(0.2)  # 1 old -> 5 new
    assert override_trial.ratio_to_factor("bonus", 1, 1) == pytest.approx(0.5)  # 1 free per 1 held
    assert override_trial.ratio_to_factor("consolidation", 10, 1) == pytest.approx(10.0)
    with pytest.raises(ValueError, match="above 0"):
        override_trial.ratio_to_factor("split", 0, 5)
    with pytest.raises(ValueError, match="split, bonus or consolidation"):
        override_trial.ratio_to_factor("rights", 1, 5)


def test_text_and_json_forms_of_a_result(session: Session) -> None:
    from scripts.trial_override import format_result

    real_split(session, with_event=False)
    result = run(session, "apply", 0.5, official=nse_file())

    text = format_result(result)
    assert "PASS  ex-day move: now -50.0% -> with this +0.0%" in text
    assert text.endswith("Result: PASSED")
    data = result.to_dict()
    assert data["event_date"] == "2026-03-12" and data["checks"][0]["name"] == "ex-day move"
