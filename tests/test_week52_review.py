"""NSE's daily 52-week file as a stored source, and the review list built from it.

The review list shows where our adjusted price disagrees with NSE, so the owner can look at each
case. It never changes prices. Rules tested here: NSE's file is stored once per date and its own
date must match; a stock is listed only when an event lies after NSE's extreme day AND our
adjusted price is off by more than the tolerance there.
"""

from __future__ import annotations

from datetime import date

import pandas as pd
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from config import settings
from src.db.models import AdjFactor, Base, JumpFlag
from src.etl import daily_update, review_list
from src.ingestion import nse_files, week52
from src.ingestion.renames import RenameChains
from tests.official_actions import add_prices

FILE_DATE = date(2026, 11, 27)
EXTREME_DAY = date(2026, 3, 2)
SPLIT_DAY = date(2026, 6, 1)
HEADER = (
    '"SYMBOL","SERIES","Adjusted_52_Week_High","52_Week_High_Date",'
    '"Adjusted_52_Week_Low","52_Week_Low_DT"'
)


def nse_text(effective: str = "27-Nov-2026") -> str:
    """A tiny NSE 52-week file in today's format."""
    row = '"ABC","EQ","120.50","10-Mar-2026","80.25","02-Jan-2026"'
    return "\n".join(['"Disclaimer"', f'"Effective for {effective}"', HEADER, row])


@pytest.fixture
def session():
    """Isolated in-memory SQLite database."""
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db


def official(rows: list[tuple[str, float, date, float, date]]) -> pd.DataFrame:
    """NSE rows as the parser returns them: symbol, high, high day, low, low day."""
    return pd.DataFrame(
        [
            {
                "symbol": sym,
                "series": "EQ",
                "official_high": high,
                "official_low": low,
                "high_date": high_day,
                "low_date": low_day,
            }
            for sym, high, high_day, low, low_day in rows
        ]
    )


def split_in_db(session: Session, symbol: str, ex_date: date = SPLIT_DAY, factor: float = 0.5):
    session.add(AdjFactor(symbol=symbol, date=ex_date, factor=factor))
    session.flush()


def stock_with_split(session: Session, symbol: str) -> None:
    """Raw 100 on the extreme day and for a month after, then a 1:2 split (factor 0.5)."""
    add_prices(session, symbol, [100.0] * 30, start=EXTREME_DAY)
    split_in_db(session, symbol)


# --- the stored source -------------------------------------------------------------------------
def test_effective_date_is_read_from_the_second_line() -> None:
    assert week52.effective_date(nse_text()) == FILE_DATE
    assert week52.effective_date("no date here") is None


def test_file_is_downloaded_once_and_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []
    monkeypatch.setattr(
        nse_files, "fetch", lambda url, **kw: calls.append(url) or nse_text().encode()
    )

    first = week52.fetch_week52(FILE_DATE)
    second = week52.fetch_week52(FILE_DATE)

    assert len(calls) == 1  # the second call read the stored copy
    assert (settings.WEEK52_DIR / f"{FILE_DATE.isoformat()}.csv").exists()
    assert list(first["symbol"]) == list(second["symbol"]) == ["ABC"]


def test_file_for_another_date_is_rejected_and_not_stored(monkeypatch: pytest.MonkeyPatch) -> None:
    """NSE can answer with another day's file; its date must equal the requested date."""
    monkeypatch.setattr(nse_files, "fetch", lambda url, **kw: nse_text("26-Nov-2026").encode())

    with pytest.raises(nse_files.BadFile):
        week52.fetch_week52(FILE_DATE)

    assert not list(settings.WEEK52_DIR.glob("*.csv"))


# --- the disagreement finder -------------------------------------------------------------------
def find(session: Session, rows: list, chains: RenameChains | None = None) -> pd.DataFrame:
    return review_list.week52_mismatches(
        session, official(rows), FILE_DATE, chains or RenameChains()
    )


def test_event_after_the_extreme_day_and_nse_did_not_adjust_is_listed(session: Session) -> None:
    stock_with_split(session, "NOADJ")

    found = find(session, [("NOADJ", 100.0, EXTREME_DAY, 100.0, EXTREME_DAY)])

    # One item per event: the high and the low are both named in one detail.
    assert list(found["symbol"]) == ["NOADJ"]
    row = found.iloc[0]
    assert "52-week high" in row["detail"] and "52-week low" in row["detail"]
    assert "NSE did not adjust" in row["detail"]
    assert (row["nse_price"], row["our_raw"], row["our_adjusted"]) == (100.0, 100.0, 50.0)
    assert row["event_date"] == SPLIT_DAY and row["factor"] == 0.5
    assert row["reason"] == review_list.REASON_WEEK52


def test_event_after_the_extreme_day_and_nse_adjusted_too_is_not_listed(session: Session) -> None:
    stock_with_split(session, "BOTH")

    assert find(session, [("BOTH", 50.0, EXTREME_DAY, 50.0, EXTREME_DAY)]).empty


def test_neither_raw_nor_adjusted_matching_is_listed_with_that_wording(session: Session) -> None:
    stock_with_split(session, "ODD")

    found = find(session, [("ODD", 70.0, EXTREME_DAY, 50.0, EXTREME_DAY)])

    assert len(found) == 1  # only the high disagrees
    assert "neither" in found.iloc[0]["detail"]


def test_a_mismatch_without_any_event_is_not_a_review_item(session: Session) -> None:
    add_prices(session, "PLAIN", [100.0] * 30, start=EXTREME_DAY)

    assert find(session, [("PLAIN", 120.0, EXTREME_DAY, 100.0, EXTREME_DAY)]).empty


def test_an_event_after_the_file_date_does_not_count(session: Session) -> None:
    """NSE's file only knows events up to its own date."""
    add_prices(session, "LATE", [100.0] * 30, start=EXTREME_DAY)
    split_in_db(session, "LATE", ex_date=date(2026, 12, 15))

    assert find(session, [("LATE", 100.0, EXTREME_DAY, 100.0, EXTREME_DAY)]).empty


def test_a_renamed_stock_is_found_under_its_old_name(session: Session) -> None:
    """NSE lists the current name; the prices and the split sit under the old one."""
    stock_with_split(session, "OLDNAME")
    chains = RenameChains(latest_map={"OLDNAME": "NEWNAME"}, former_map={"NEWNAME": ["OLDNAME"]})

    found = find(session, [("NEWNAME", 100.0, EXTREME_DAY, 100.0, EXTREME_DAY)], chains)

    assert set(found["symbol"]) == {"NEWNAME"}


# --- the combined list -------------------------------------------------------------------------
def test_review_list_has_all_three_reasons(session: Session) -> None:
    stock_with_split(session, "NOADJ")
    session.add(
        JumpFlag(
            symbol="GAPPY",
            date=date(2026, 5, 5),
            prev_close=100,
            open=40,
            gap=-0.6,
            status="no_action",
        )
    )
    # A 1:2 split whose price did not move: the adjusted ex-day return is about +100%.
    add_prices(session, "STUCK", [100.0] * 10, start=date(2026, 4, 1))
    split_in_db(session, "STUCK", ex_date=date(2026, 4, 5))

    result = review_list.build_review_list(
        session, official([("NOADJ", 100.0, EXTREME_DAY, 100.0, EXTREME_DAY)]), FILE_DATE
    )

    assert set(result["reason"]) == {
        review_list.REASON_WEEK52,
        review_list.REASON_GAP,
        review_list.REASON_CONTINUITY,
    }
    assert list(result.columns) == review_list.REVIEW_COLUMNS
    assert result[result["reason"] == review_list.REASON_GAP].iloc[0]["symbol"] == "GAPPY"


def test_gap_flags_that_found_an_action_are_not_listed(session: Session) -> None:
    session.add(
        JumpFlag(
            symbol="DONE",
            date=date(2026, 5, 5),
            prev_close=100,
            open=40,
            gap=-0.6,
            status="found_action",
        )
    )

    result = review_list.build_review_list(session, official([]), FILE_DATE)

    assert result.empty


@pytest.mark.parametrize(
    ("gap", "listed"),
    [
        (0.20, False),  # up to the daily circuit limit: a real move, a split can never cause it
        (0.205, False),  # tick rounding of a 20% limit
        (0.30, True),  # above any circuit limit: needs a look
        (-0.20, True),  # a down gap may be a missing 5:4 bonus, so it stays
        (-0.05, True),
    ],
)
def test_upward_circuit_limit_gaps_are_not_listed(
    session: Session, gap: float, listed: bool
) -> None:
    session.add(
        JumpFlag(
            symbol="CIRCUIT",
            date=date(2026, 5, 5),
            prev_close=100,
            open=100 * (1 + gap),
            gap=gap,
            status="no_action",
        )
    )

    result = review_list.build_review_list(session, official([]), FILE_DATE)

    assert (not result.empty) is listed


def test_review_list_is_written_to_the_review_folder(session: Session) -> None:
    stock_with_split(session, "NOADJ")

    count = review_list.write_review_list(
        session, official([("NOADJ", 100.0, EXTREME_DAY, 100.0, EXTREME_DAY)]), FILE_DATE
    )

    saved = pd.read_csv(settings.REVIEW_DIR / "review_list.csv")
    assert count == len(saved) == 1  # high and low of one event are one item
    assert list(saved.columns) == review_list.REVIEW_COLUMNS


# --- the daily step ----------------------------------------------------------------------------
def test_step_reports_and_continues_when_nse_file_is_unavailable(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A missing 52-week file must not stop the daily update."""

    def broken(d: date):
        raise nse_files.FetchFailed("NSE is down")

    monkeypatch.setattr(week52, "fetch_week52", broken)
    add_prices(session, "ANY", [100.0], start=FILE_DATE)

    result = daily_update.step_build_review_list(
        session, daily_update.UpdateContext(today=FILE_DATE)
    )

    assert result["skipped"].startswith("NSE 52-week file")


def test_step_stores_the_file_and_writes_the_list(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    stock_with_split(session, "NOADJ")
    monkeypatch.setattr(
        week52,
        "fetch_week52",
        lambda d: official([("NOADJ", 100.0, EXTREME_DAY, 100.0, EXTREME_DAY)]),
    )
    add_prices(session, "ANY", [100.0], start=FILE_DATE)

    result = daily_update.step_build_review_list(
        session, daily_update.UpdateContext(today=FILE_DATE)
    )

    assert result == {"file_date": "2026-11-27", "review_items": 1}  # one item per event
    assert (settings.REVIEW_DIR / "review_list.csv").exists()
