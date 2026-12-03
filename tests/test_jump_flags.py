"""Gap flags: spot big overnight gaps, look the stock up on NSE by symbol, remember the answer.

Real case: CCAVENUE closed 13.83 on 12 Oct 2026 and opened 135.65 on 19 Oct. NSE lists a
consolidation for it with NO ex-date (record date 13 Oct 2026), so the date-window download
never returned it; asking NSE by symbol does.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

import pandas as pd
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from config import settings
from src.db.models import Base, CorporateAction, DailyPrice, JumpFlag, SymbolChange
from src.etl import daily_update
from src.etl.jump_flags import (
    find_gap_flags,
    lookup_flagged_symbols,
    run_jump_flag_check,
    save_flags,
)
from src.ingestion.corporate_actions import NSEDownloadError, build_action_rows
from src.ingestion.corporate_actions_store import get_price_adjustment_events

NOW = datetime(2026, 11, 29, 12, 0)
TODAY = date(2026, 11, 29)


def prices(rows: list[tuple[str, str, float, float]]) -> pd.DataFrame:
    """Rows of (symbol, date, open, close)."""
    return pd.DataFrame(rows, columns=["symbol", "date", "open", "close"]).assign(
        date=lambda f: pd.to_datetime(f["date"]).dt.date
    )


def api_row(symbol: str, ex: str, rec: str, subject: str, fv: str = "10") -> dict:
    """One row as NSE's API returns it (``-`` where there is no date)."""
    return {
        "symbol": symbol,
        "comp": f"{symbol} Limited",
        "series": "EQ",
        "subject": subject,
        "exDate": ex,
        "recDate": rec,
        "isin": "INE483S01038",
        "faceVal": fv,
    }


CONSOLIDATION = "Consolidation Of Equity Shares From Re 1 Per Share To Rs 10 Per Share"


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db


class FakeDownloader:
    """Stands in for NSEReportsDownloader: canned replies per symbol, records what was asked."""

    def __init__(self, replies: dict[str, list[dict] | Exception]):
        self.replies = replies
        self.asked: list[str] = []

    def fetch_symbol_actions(self, symbol: str) -> list[dict]:
        self.asked.append(symbol)
        reply = self.replies.get(symbol, [])
        if isinstance(reply, Exception):
            raise reply
        return reply


# ---------------------------------------------------------------------------
# find_gap_flags
# ---------------------------------------------------------------------------
def test_flags_a_gap_of_twenty_percent_or_more_in_both_directions() -> None:
    frame = prices(
        [
            ("UP", "2026-10-12", 14.9, 13.83),
            ("UP", "2026-10-19", 135.65, 130.05),  # consolidation: opens 881% above
            ("DOWN", "2026-03-04", 98.0, 100.0),
            ("DOWN", "2026-03-05", 80.0, 79.0),  # exactly -20%
            ("QUIET", "2026-03-04", 98.0, 100.0),
            ("QUIET", "2026-03-05", 80.5, 79.0),  # -19.5%: not a flag
        ]
    )

    flags = find_gap_flags(frame)

    assert flags[["symbol", "date"]].values.tolist() == [
        ["DOWN", date(2026, 3, 5)],
        ["UP", date(2026, 10, 19)],
    ]
    up = flags[flags.symbol == "UP"].iloc[0]
    assert (up.prev_close, up.open) == (13.83, 135.65)
    assert up.gap == pytest.approx(135.65 / 13.83 - 1)


def test_gap_uses_each_symbols_own_previous_close_never_another_stocks() -> None:
    """Shifting happens inside each symbol: interleaved symbols must not leak into each other."""
    frame = prices(
        [
            ("AAA", "2026-03-04", 100.0, 100.0),
            ("BBB", "2026-03-04", 10.0, 10.0),
            ("AAA", "2026-03-05", 101.0, 101.0),  # vs AAA 100: quiet (vs BBB 10 it would flag)
            ("BBB", "2026-03-05", 10.2, 10.2),
        ]
    )

    assert find_gap_flags(frame).empty  # and a symbol's first row has no previous close


def test_input_order_does_not_matter() -> None:
    frame = prices(
        [
            ("UP", "2026-10-19", 135.65, 130.05),
            ("UP", "2026-10-12", 14.9, 13.83),
        ]
    )

    assert find_gap_flags(frame)["date"].tolist() == [date(2026, 10, 19)]


def test_penny_prices_and_rights_entitlement_tickers_are_skipped() -> None:
    frame = prices(
        [
            ("PENNY", "2026-03-04", 1.0, 1.5),
            ("PENNY", "2026-03-05", 3.0, 3.0),  # previous close 1.5 is below the minimum price
            ("OLIL-RE", "2026-03-04", 5.0, 5.0),
            ("OLIL-RE", "2026-03-05", 2.0, 2.0),  # rights entitlement ticker
            ("BHANDA-RE2", "2026-03-04", 5.0, 5.0),
            ("BHANDA-RE2", "2026-03-05", 2.0, 2.0),
            ("BAJAJ-AUTO", "2026-03-04", 100.0, 100.0),
            ("BAJAJ-AUTO", "2026-03-05", 40.0, 40.0),  # a real stock whose name has a hyphen
        ]
    )

    assert find_gap_flags(frame)["symbol"].tolist() == ["BAJAJ-AUTO"]


def test_threshold_comes_from_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    frame = prices([("AAA", "2026-03-04", 100.0, 100.0), ("AAA", "2026-03-05", 150.0, 150.0)])
    monkeypatch.setattr(settings, "JUMP_FLAG_GAP_PCT", 0.60)

    assert find_gap_flags(frame).empty


# ---------------------------------------------------------------------------
# save_flags
# ---------------------------------------------------------------------------
def test_saving_the_same_flag_twice_keeps_one_row_and_its_status(session: Session) -> None:
    flags = find_gap_flags(
        prices([("UP", "2026-10-12", 14.9, 13.83), ("UP", "2026-10-19", 135.65, 1)])
    )

    assert save_flags(session, flags) == 1
    session.scalars(select(JumpFlag)).one().status = "no_action"
    assert save_flags(session, flags) == 0  # already known: nothing new

    row = session.scalars(select(JumpFlag)).one()
    assert (row.symbol, row.date, row.status, row.check_count) == (
        "UP",
        date(2026, 10, 19),
        "no_action",
        0,
    )


# ---------------------------------------------------------------------------
# build_action_rows: an action with no ex-date uses its record date
# ---------------------------------------------------------------------------
def test_action_without_ex_date_uses_the_record_date() -> None:
    rows, _ = build_action_rows([api_row("CCAVENUE", "-", "13-Oct-2026", CONSOLIDATION)], NOW)

    (row,) = rows
    assert row["ex_date"] == date(2026, 10, 13)
    assert row["record_date"] == date(2026, 10, 13)
    assert (row["action_type"], row["parse_status"], row["price_factor"]) == (
        "CONSOLIDATION",
        "exact",
        10.0,
    )


def test_action_with_neither_date_is_left_out() -> None:
    rows, _ = build_action_rows([api_row("NODATES", "-", "-", CONSOLIDATION)], NOW)

    assert rows == []


# ---------------------------------------------------------------------------
# lookup_flagged_symbols
# ---------------------------------------------------------------------------
def flag(session: Session, symbol: str, day: date, **changes) -> JumpFlag:
    row = JumpFlag(symbol=symbol, date=day, prev_close=10, open=100, gap=9, status="new", **changes)
    session.add(row)
    session.flush()
    return row


def test_lookup_stores_a_record_date_only_action_and_marks_the_flag(session: Session) -> None:
    flag(session, "CCAVENUE", date(2026, 10, 19))
    downloader = FakeDownloader(
        {"CCAVENUE": [api_row("CCAVENUE", "-", "13-Oct-2026", CONSOLIDATION)]}
    )

    result = lookup_flagged_symbols(session, downloader, TODAY)

    assert result == {"looked_up": 1, "found_action": 1, "no_action": 0, "failed": 0}
    stored = session.scalars(select(CorporateAction)).one()
    assert (stored.symbol, stored.ex_date, float(stored.price_factor)) == (
        "CCAVENUE",
        date(2026, 10, 13),
        10.0,
    )
    marked = session.scalars(select(JumpFlag)).one()
    assert (marked.status, marked.check_count) == ("found_action", 1)
    # ...and the adjustment code now sees it: rows before 13 Oct get a factor of 10.
    events, _ = get_price_adjustment_events(session)
    assert events[["symbol", "date", "factor"]].values.tolist() == [
        ["CCAVENUE", date(2026, 10, 13), 10.0]
    ]


def test_lookup_without_a_price_moving_action_marks_no_action(session: Session) -> None:
    flag(session, "NEWSCO", date(2026, 11, 2))
    dividend = api_row("NEWSCO", "30-Oct-2026", "30-Oct-2026", "Dividend - Rs 2 Per Share")

    result = lookup_flagged_symbols(session, FakeDownloader({"NEWSCO": [dividend]}), TODAY)

    assert result["no_action"] == 1 and result["found_action"] == 0
    assert session.scalars(select(JumpFlag)).one().status == "no_action"


def test_a_failed_lookup_is_retried_later_and_does_not_stop_the_run(session: Session) -> None:
    flag(session, "FLAKY", date(2026, 11, 2))
    flag(session, "FINE", date(2026, 11, 3))
    downloader = FakeDownloader({"FLAKY": NSEDownloadError("timeout")})

    result = lookup_flagged_symbols(session, downloader, TODAY)

    assert result["failed"] == 1 and result["no_action"] == 1
    statuses = {f.symbol: f.status for f in session.scalars(select(JumpFlag))}
    assert statuses == {"FLAKY": "new", "FINE": "no_action"}


def test_recheck_only_old_enough_flags_inside_the_recheck_window(session: Session) -> None:
    """A no_action flag is asked again after JUMP_FLAG_RECHECK_DAYS, but not forever."""
    due = TODAY - timedelta(days=settings.JUMP_FLAG_RECHECK_DAYS + 1)
    window = timedelta(days=settings.JUMP_FLAG_RECHECK_WINDOW_DAYS)
    due_flag = flag(session, "DUE", TODAY - timedelta(days=20))
    due_flag.status, due_flag.checked_at = "no_action", datetime.combine(due, datetime.min.time())
    fresh = flag(session, "FRESH", TODAY - timedelta(days=20))
    fresh.status, fresh.checked_at = "no_action", datetime.combine(TODAY, datetime.min.time())
    ancient = flag(session, "ANCIENT", TODAY - window - timedelta(days=5))
    ancient.status, ancient.checked_at = "no_action", datetime.combine(due, datetime.min.time())
    downloader = FakeDownloader({})

    lookup_flagged_symbols(session, downloader, TODAY)

    assert downloader.asked == ["DUE"]


# ---------------------------------------------------------------------------
# The whole job and the daily step
# ---------------------------------------------------------------------------
def add_prices(session: Session, symbol: str, rows: list[tuple[str, float, float]]) -> None:
    for day, open_, close in rows:
        session.add(
            DailyPrice(
                symbol=symbol,
                date=date.fromisoformat(day),
                open=open_,
                high=max(open_, close),
                low=min(open_, close),
                close=close,
                volume=1000,
            )
        )
    session.flush()


def test_whole_job_flags_then_looks_up_and_second_run_asks_nothing_new(session: Session) -> None:
    add_prices(
        session,
        "CCAVENUE",
        [
            ("2026-10-09", 15.05, 14.90),
            ("2026-10-12", 14.91, 13.83),
            ("2026-10-19", 135.65, 130.05),
        ],
    )
    add_prices(session, "QUIET", [("2026-10-09", 100.0, 100.0), ("2026-10-12", 101.0, 100.5)])
    reply = {"CCAVENUE": [api_row("CCAVENUE", "-", "13-Oct-2026", CONSOLIDATION)]}
    downloader = FakeDownloader(reply)

    first = run_jump_flag_check(session, downloader, TODAY)
    second = run_jump_flag_check(session, downloader, TODAY)

    assert first == {
        "flagged": 1,
        "new_flags": 1,
        "looked_up": 1,
        "found_action": 1,
        "no_action": 0,
        "failed": 0,
    }
    assert second["new_flags"] == 0 and second["looked_up"] == 0  # a found flag is not re-asked
    assert downloader.asked == ["CCAVENUE"]


def test_funds_are_never_flagged(session: Session) -> None:
    for day, price in [("2026-10-09", 100.0), ("2026-10-12", 10.0)]:
        session.add(
            DailyPrice(
                symbol="GOLDETF",
                date=date.fromisoformat(day),
                isin="INF204KB14I2",
                open=price,
                high=price,
                low=price,
                close=price,
                volume=1,
            )
        )
    session.flush()

    assert run_jump_flag_check(session, FakeDownloader({}), TODAY)["flagged"] == 0


def test_daily_step_runs_the_check_with_the_update_date(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen = {}
    monkeypatch.setattr(
        "src.etl.jump_flags.run_jump_flag_check",
        lambda s, today: (
            seen.update(today=today)
            or {"flagged": 0, "new_flags": 0, "looked_up": 0, "found_action": 0, "no_action": 0}
        ),
    )

    result = daily_update.step_check_jump_flags(session, daily_update.UpdateContext(today=TODAY))

    assert seen == {"today": TODAY} and result["flagged"] == 0


def test_a_gap_already_explained_by_a_stored_action_is_not_sent_to_nse(session: Session) -> None:
    session.add(
        CorporateAction(
            symbol="SPLITCO",
            ex_date=date(2026, 3, 5),
            series="EQ",
            action_type="SPLIT",
            part_no=0,
            subject="Split",
            subject_hash="x",
            price_factor=0.5,
            parse_status="exact",
        )
    )
    flag(session, "SPLITCO", date(2026, 3, 5))
    downloader = FakeDownloader({})

    result = lookup_flagged_symbols(session, downloader, TODAY)

    assert downloader.asked == []
    assert result["found_action"] == 1 and result["looked_up"] == 0
    assert session.scalars(select(JumpFlag)).one().status == "found_action"


def test_a_gap_is_explained_by_an_action_filed_under_another_name_of_the_stock(
    session: Session,
) -> None:
    """MOTHERSUMI gapped -33% on 5 Jul 2017 and NSE's bonus is stored under MOTHERSON, the name
    the stock has today. The flag looked at the old symbol only, called it "no_action" and put
    a real bonus on the owner's review list; the stock's other names must count."""
    session.add(
        SymbolChange(old_symbol="OLDNAME", new_symbol="NEWNAME", effective_date=date(2026, 6, 1))
    )
    session.add(
        CorporateAction(
            symbol="NEWNAME",
            ex_date=date(2026, 3, 5),
            series="EQ",
            action_type="BONUS",
            part_no=0,
            subject="Bonus 1:2",
            subject_hash="y",
            price_factor=2 / 3,
            parse_status="exact",
        )
    )
    flag(session, "OLDNAME", date(2026, 3, 5))
    downloader = FakeDownloader({})

    result = lookup_flagged_symbols(session, downloader, TODAY)

    assert downloader.asked == []
    assert result["found_action"] == 1
    assert session.scalars(select(JumpFlag)).one().status == "found_action"


def test_an_action_of_an_unrelated_stock_does_not_explain_a_gap(session: Session) -> None:
    session.add(
        SymbolChange(old_symbol="OLDNAME", new_symbol="NEWNAME", effective_date=date(2026, 6, 1))
    )
    session.add(
        CorporateAction(
            symbol="OTHERCO",
            ex_date=date(2026, 3, 5),
            series="EQ",
            action_type="BONUS",
            part_no=0,
            subject="Bonus 1:2",
            subject_hash="z",
            price_factor=2 / 3,
            parse_status="exact",
        )
    )
    flag(session, "OLDNAME", date(2026, 3, 5))
    downloader = FakeDownloader({"OLDNAME": []})

    lookup_flagged_symbols(session, downloader, TODAY)

    assert downloader.asked == ["OLDNAME"]
    assert session.scalars(select(JumpFlag)).one().status == "no_action"


def test_a_gap_weeks_after_the_action_is_explained_when_the_stock_was_halted(
    session: Session,
) -> None:
    """KAUSHALYA: consolidation 12 Jan 2024, trading resumed on 6 Feb 2024 (25 days later)."""
    flag(session, "HALTED", date(2024, 2, 6))
    action = api_row("HALTED", "-", "12-Jan-2024", CONSOLIDATION)
    downloader = FakeDownloader({"HALTED": [action]})

    lookup_flagged_symbols(session, downloader, date(2024, 2, 7))

    assert session.scalars(select(JumpFlag)).one().status == "found_action"


def test_an_action_long_before_or_just_after_the_gap_does_not_explain_it() -> None:
    from src.etl.jump_flags import explains_gap

    gap = date(2026, 3, 1)
    assert explains_gap(gap - timedelta(days=settings.JUMP_FLAG_MATCH_DAYS_BEFORE), gap)
    assert not explains_gap(gap - timedelta(days=settings.JUMP_FLAG_MATCH_DAYS_BEFORE + 1), gap)
    assert explains_gap(gap + timedelta(days=settings.JUMP_FLAG_MATCH_DAYS_AFTER), gap)
    assert not explains_gap(gap + timedelta(days=settings.JUMP_FLAG_MATCH_DAYS_AFTER + 1), gap)


def test_a_symbol_that_keeps_failing_is_given_up_after_the_maximum_tries(
    session: Session,
) -> None:
    flag(session, "BLOCKED", date(2026, 11, 2))
    downloader = FakeDownloader({"BLOCKED": NSEDownloadError("blocked")})

    for _ in range(settings.JUMP_FLAG_MAX_TRIES + 3):
        lookup_flagged_symbols(session, downloader, TODAY)

    assert downloader.asked == ["BLOCKED"] * settings.JUMP_FLAG_MAX_TRIES
    assert session.scalars(select(JumpFlag)).one().status == "new"


def test_old_flags_are_rejudged_against_actions_stored_later(session: Session) -> None:
    """A no_action flag becomes found_action once a matching action is stored, with no NSE call."""
    add_prices(session, "LATER", [("2026-10-09", 100.0, 100.0), ("2026-10-12", 30.0, 30.0)])
    downloader = FakeDownloader({})
    run_jump_flag_check(session, downloader, TODAY)  # flagged, NSE lists nothing: no_action
    assert session.scalars(select(JumpFlag)).one().status == "no_action"
    session.add(
        CorporateAction(
            symbol="LATER",
            ex_date=date(2026, 10, 12),
            series="EQ",
            action_type="BONUS",
            part_no=0,
            subject="Bonus",
            subject_hash="y",
            price_factor=0.3,
            parse_status="exact",
        )
    )
    session.flush()

    run_jump_flag_check(session, downloader, TODAY)

    assert session.scalars(select(JumpFlag)).one().status == "found_action"
