"""check_adjusted_parity: the new computation must equal the stored adj_* values, row by row."""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from scripts.check_adjusted_parity import check_adjusted_parity
from src.db.models import AdjFactor, Base, DailyPrice


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db


def seed(session: Session, stored_close_before_split: float = 100.0) -> None:
    """SPLITCO: raw 200, 100; 2:1 split on day 2, so the stored adjusted values are 100 and 100."""
    for day, raw, adj in ((date(2024, 5, 1), 200.0, stored_close_before_split),
                          (date(2024, 5, 2), 100.0, 100.0)):  # fmt: skip
        session.add(
            DailyPrice(
                symbol="SPLITCO", date=day, open=raw, high=raw, low=raw, close=raw, volume=1000,
                adj_open=adj, adj_high=adj, adj_low=adj, adj_close=adj,
                adj_volume=2000 if day.day == 1 else 1000,
            )
        )  # fmt: skip
    session.add(
        AdjFactor(symbol="SPLITCO", date=date(2024, 5, 2), factor=0.5, ratio_kind="material")
    )
    session.flush()


def test_identical_values_give_zero_differences(session: Session) -> None:
    seed(session)

    result = check_adjusted_parity(session)

    assert result["rows"] == 2 and result["compared"] == 2 and result["mismatched_rows"] == 0


def test_a_stale_stored_value_is_reported_with_its_column(session: Session) -> None:
    seed(session, stored_close_before_split=200.0)  # the stored value ignored the split

    result = check_adjusted_parity(session)

    assert result["mismatched_rows"] == 1
    assert result["by_column"]["adj_close"] == 1
    assert result["examples"][0][:2] == ("SPLITCO", date(2024, 5, 1))


def test_rows_never_adjusted_are_counted_not_compared(session: Session) -> None:
    session.add(
        DailyPrice(
            symbol="NEWCO", date=date(2024, 5, 1), open=10, high=10, low=10, close=10, volume=5
        )
    )
    session.flush()

    result = check_adjusted_parity(session)

    assert (
        result["stored_missing"] == 1 and result["compared"] == 0 and result["mismatched_rows"] == 0
    )
