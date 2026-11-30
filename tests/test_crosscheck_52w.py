"""The 52-week cross-check reads NSE's file in both header spellings and uses NSE's window.

Measured on 14 real NSE files (2020-2026, equity only): NSE's window ends the DAY BEFORE the file
date and reaches back 366 days. The old window (365 days, including the file date) caused about
96% of the mismatches that looked like data errors.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from config import settings
from scripts.crosscheck_52w import our_levels, parse_52_wk_csv
from src.db.models import Base
from tests.official_actions import add_prices

CHECK_DATE = date(2026, 11, 27)

OLD_HEADER = (
    '"SYMBOL","SERIES","Adjusted 52_Week_High","52_Week_High_Date",'
    '"Adjusted 52_Week_Low","52_Week_Low_DT"'
)
NEW_HEADER = OLD_HEADER.replace("Adjusted 52_Week", "Adjusted_52_Week")


def nse_file(header: str) -> str:
    """A tiny NSE 52-week file: disclaimer line, effective-date line, header, one stock."""
    row = '"ABC","EQ","120.50","10-Mar-2026","80.25","02-Jan-2026"'
    return "\n".join(["Disclaimer text", "Effective Date : 27-Nov-2026", header, row])


@pytest.fixture
def session():
    """Isolated in-memory SQLite database."""
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db


@pytest.mark.parametrize("header", [OLD_HEADER, NEW_HEADER], ids=["space", "underscore"])
def test_parser_accepts_both_header_spellings(header: str) -> None:
    """NSE renamed 'Adjusted 52_Week_High' to 'Adjusted_52_Week_High' around Sep 2025."""
    frame = parse_52_wk_csv(nse_file(header))

    row = frame.iloc[0]
    assert (row["symbol"], row["official_high"], row["official_low"]) == ("ABC", 120.5, 80.25)


def test_parser_returns_the_days_of_the_extremes_as_dates() -> None:
    """The day NSE says the high and low happened is a date, not text."""
    row = parse_52_wk_csv(nse_file(NEW_HEADER)).iloc[0]

    assert row["high_date"] == date(2026, 3, 10)
    assert row["low_date"] == date(2026, 1, 2)


def test_our_levels_leave_out_the_check_date_itself(session: Session) -> None:
    """NSE's file for day D covers up to D-1: a record set on D does not count yet."""
    add_prices(session, "TODAY", [100.0], start=CHECK_DATE - timedelta(days=1))
    add_prices(session, "TODAY", [500.0], start=CHECK_DATE)

    high, _ = our_levels(session, CHECK_DATE)["TODAY"]

    assert high == 100.0


def test_our_levels_window_reaches_back_366_days(session: Session) -> None:
    """A day exactly 366 days before the file date counts, 367 days before does not."""
    assert settings.CROSSCHECK_WINDOW_DAYS == 366
    add_prices(session, "EDGE", [300.0], start=CHECK_DATE - timedelta(days=366))
    add_prices(session, "OLDER", [300.0], start=CHECK_DATE - timedelta(days=367))
    add_prices(session, "OLDER", [100.0], start=CHECK_DATE - timedelta(days=5))

    levels = our_levels(session, CHECK_DATE)

    assert levels["EDGE"][0] == 300.0
    assert levels["OLDER"][0] == 100.0
