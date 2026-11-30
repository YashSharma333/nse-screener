"""refresh_adjustment_events: keep ``adj_factors`` equal to the events that adjust prices.

Adjusted prices are no longer stored. The only thing kept is the small ``adj_factors`` table
(the applied events), and it must change only when the events change, because a change in it
makes the indicator cache rebuild.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from config import settings
from src.db.models import AdjFactor, Base, CorporateAction
from src.etl.adjust import (
    CorporateActionsMissingError,
    refresh_adjustment_events,
    write_adjustment_reports,
)
from tests.official_actions import add_official_action, add_placeholder_action, add_prices


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db


def stored(session: Session) -> list[tuple[str, date, float]]:
    rows = session.scalars(select(AdjFactor).order_by(AdjFactor.symbol, AdjFactor.date)).all()
    return [(r.symbol, r.date, float(r.factor)) for r in rows]


def seed_split(session: Session, factor: float = 0.5) -> date:
    days = add_prices(session, "SPLITCO", [200.0, 200.0, 100.0], start=date(2024, 5, 1))
    add_official_action(session, "SPLITCO", days[2], factor=factor)
    return days[2]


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


def test_a_future_event_is_not_applied(session: Session) -> None:
    add_prices(session, "FUTURE", [10.0, 10.0], start=date(2024, 5, 1))
    add_official_action(session, "FUTURE", date(2030, 1, 1), factor=0.5)

    assert refresh_adjustment_events(session=session) == 0
    assert stored(session) == []


def test_an_owner_override_replaces_the_official_event(session: Session, tmp_path: Path) -> None:
    ex_date = seed_split(session)
    overrides = tmp_path / "overrides.csv"
    overrides.write_text(f"symbol,date,action,factor,reason\nSPLITCO,{ex_date},apply,0.2,test\n")

    refresh_adjustment_events(session=session, overrides_path=overrides)

    assert stored(session) == [("SPLITCO", ex_date, 0.2)]


def test_an_empty_corporate_actions_table_stops_with_a_clear_error(session: Session) -> None:
    add_prices(session, "ANY", [1.0, 1.0])

    with pytest.raises(CorporateActionsMissingError):
        refresh_adjustment_events(session=session)


def test_the_review_reports_are_written_on_request(session: Session) -> None:
    seed_split(session)

    write_adjustment_reports(session=session)

    assert (settings.REPORTS_DIR / "adj_events_review.csv").exists()
