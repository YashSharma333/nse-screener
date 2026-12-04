"""The 52-week cross-check reads NSE's file in both header spellings and uses NSE's window.

Measured on 14 real NSE files (2020-2026, equity only): NSE's window ends the DAY BEFORE the file
date and reaches back 366 days. The old window (365 days, including the file date) caused about
96% of the mismatches that looked like data errors.
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from config import settings
from scripts.crosscheck_52w import (
    official_levels,
    our_levels,
    parse_52_wk_csv,
    print_summary,
    run_crosscheck_for_date,
)
from src.db.models import AdjFactor, Base, DailyPrice
from src.ingestion import nse_files
from src.ingestion.week52 import file_date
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


def test_official_levels_rejects_a_file_for_another_day(monkeypatch: pytest.MonkeyPatch) -> None:
    """NSE can answer with another day's file; its levels must never be compared as ours."""
    monkeypatch.setattr(nse_files, "fetch", lambda _url: nse_file(NEW_HEADER))  # 27 Nov file

    with pytest.raises(nse_files.WrongDateFile):
        official_levels(CHECK_DATE - timedelta(days=1))


def test_official_levels_rejects_a_file_without_its_date(monkeypatch: pytest.MonkeyPatch) -> None:
    """A file whose date line cannot be read cannot prove which day it is for."""
    undated = nse_file(NEW_HEADER).replace("Effective Date : 27-Nov-2026", "Effective Date :")
    monkeypatch.setattr(nse_files, "fetch", lambda _url: undated)

    with pytest.raises(nse_files.BadFile):
        official_levels(CHECK_DATE)


def test_official_levels_accepts_the_file_for_the_requested_day(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The matching file is read as before."""
    monkeypatch.setattr(nse_files, "fetch", lambda _url: nse_file(NEW_HEADER).encode())

    assert list(official_levels(CHECK_DATE)["symbol"]) == ["ABC"]


@pytest.mark.parametrize(
    "line", ["Effective Date : 27-Nov-2026", '"Effective for 27-Nov-2026"'], ids=["colon", "for"]
)
def test_file_date_reads_the_date_line(line: str) -> None:
    """Line 2 of NSE's file carries its date; both wordings seen in the files are read."""
    content = "\n".join(["Disclaimer text", line, NEW_HEADER])

    assert file_date(content) == CHECK_DATE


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


def _add_factor(session: Session, symbol: str, ex_date: date, factor: float) -> None:
    """Insert one adj_factors row (a split/bonus that applies to every row before ``ex_date``)."""
    session.add(AdjFactor(symbol=symbol, date=ex_date, factor=factor))
    session.flush()


def test_crosscheck_flags_difference_over_tolerance_and_does_not_modify_prices(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """52-week cross-check flags discrepancies and leaves database prices completely untouched."""
    check_day = date(2024, 11, 18)
    # Add prices for CHECK_SYM in DB
    add_prices(session, "CHECK_SYM", [100.0, 150.0, 120.0], start=date(2024, 11, 1))

    # Fake official 52-week CSV with official high = 200.0 (ours is 150.0 -> difference 25%)
    fake_csv = (
        b'"Disclaimer - The Data..."\n'
        b'"Effective for 18-Nov-2024"\n'
        b'"SYMBOL","SERIES","Adjusted 52_Week_High","52_Week_High_Date",'
        b'"Adjusted 52_Week_Low","52_Week_Low_DT"\n'
        b'"CHECK_SYM","EQ","200.00","01-AUG-2024","100.00","17-NOV-2023"\n'
    )

    monkeypatch.setattr(nse_files, "fetch", lambda _url: fake_csv)

    # Record DB state before crosscheck
    before_prices = [
        (r.open, r.high, r.low, r.close, r.volume)
        for r in session.scalars(select(DailyPrice)).all()
    ]

    recs = run_crosscheck_for_date(check_day, session)
    assert len(recs) == 2  # 52W_HIGH and 52W_LOW

    high_rec = next(r for r in recs if r["metric"] == "52W_HIGH")
    assert high_rec["symbol"] == "CHECK_SYM"
    assert high_rec["official"] == 200.0
    assert high_rec["ours"] == 150.0
    assert high_rec["difference_pct"] == 25.0

    # Verify DB prices were not touched at all
    after_prices = [
        (r.open, r.high, r.low, r.close, r.volume)
        for r in session.scalars(select(DailyPrice)).all()
    ]
    assert before_prices == after_prices


def test_crosscheck_summary_states_the_definition_and_passes_or_fails(
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The printed summary names the 366-day definition; above the tolerance it says FAIL."""
    close = pd.DataFrame(
        [
            {
                "date": "2024-11-18",
                "symbol": "AAA",
                "metric": "52W_HIGH",
                "official": 100.0,
                "ours": 100.5,
                "difference_pct": 0.5,
            }
        ]
    )
    far = close.assign(difference_pct=25.0)

    assert print_summary(close) is True
    first = capsys.readouterr().out
    assert "366 calendar days" in first and "not the 252-bar cache column" in first
    assert "Result: PASS" in first

    assert print_summary(far) is False
    assert "Result: FAIL" in capsys.readouterr().out
    assert print_summary(close.iloc[0:0]) is False  # nothing compared is not a pass


def test_our_levels_ignore_events_after_the_check_date(session: Session) -> None:
    """NSE's file is adjusted as of its own date: a later split must not change our level.

    Raw high 100 on 1 Nov; a 1:2 split (factor 0.5) on 20 Nov is AFTER the check date 10 Nov,
    so the as-of level stays 100 (adjusted to today it would be 50).
    """
    add_prices(session, "LATE", [100.0, 90.0], start=date(2024, 11, 1))
    _add_factor(session, "LATE", date(2024, 11, 20), 0.5)

    levels = our_levels(session, date(2024, 11, 10))

    assert levels["LATE"] == (100.0, 90.0)


def test_our_levels_apply_events_inside_the_window_to_earlier_rows_only(session: Session) -> None:
    """A split on 5 Nov (before the check date) halves rows before it and not rows after it."""
    add_prices(session, "SPLITTER", [100.0] * 8, start=date(2024, 11, 1))  # 1..8 Nov
    _add_factor(session, "SPLITTER", date(2024, 11, 5), 0.5)

    high, low = our_levels(session, date(2024, 11, 10))["SPLITTER"]

    assert high == 100.0  # rows on or after the ex-date are untouched
    assert low == 50.0  # rows before the ex-date are halved


def test_our_levels_stack_several_events_in_the_window(session: Session) -> None:
    """Two events after a row multiply: 0.5 on 5 Nov and 0.2 on 7 Nov take 1 Nov's 100 to 10."""
    add_prices(session, "TWICE", [100.0] * 8, start=date(2024, 11, 1))
    _add_factor(session, "TWICE", date(2024, 11, 5), 0.5)
    _add_factor(session, "TWICE", date(2024, 11, 7), 0.2)

    high, low = our_levels(session, date(2024, 11, 10))["TWICE"]

    assert (high, low) == (100.0, 10.0)


def test_whole_run_skips_an_unreadable_date_writes_the_report_and_sorts_worst_first(
    session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    """One bad NSE file must not stop the run; the CSV lists the biggest difference first."""
    import scripts.crosscheck_52w as cc

    good, bad = date(2026, 11, 26), date(2026, 11, 27)

    def fake_check(day: date, _session: Session, chains: object = None) -> list[dict]:
        if day == bad:
            raise nse_files.BadFile("unreadable")
        row = {"date": day, "symbol": "AAA", "metric": "52W_HIGH", "official": 100.0}
        return [
            {**row, "ours": 100.5, "difference_pct": 0.5},
            {**row, "symbol": "BBB", "ours": 125.0, "difference_pct": 25.0},
        ]

    monkeypatch.setattr(cc, "run_crosscheck_for_date", fake_check)

    report = cc.crosscheck_52w(dates=[good, bad], session=session)

    assert list(report["symbol"]) == ["BBB", "AAA"]
    saved = pd.read_csv(settings.REPORTS_DIR / "adj_crosscheck.csv")
    assert list(saved["difference_pct"]) == [25.0, 0.5]


def test_our_levels_apply_a_new_name_split_to_rows_under_the_old_name(session: Session) -> None:
    """Regression (JSWDULUX, AQYLON): a 10:1 split filed under the new name must also scale the
    rows still stored under the old name. Before the fix those rows stayed raw and the 52-week
    high came out 10x NSE's.

    OLDCO trades at 1000 on 1-4 Nov, is renamed NEWCO on 5 Nov (same ISIN), and NEWCO splits
    10:1 on 7 Nov. Adjusted as of 10 Nov, every row is 100.
    """
    from src.db.models import SymbolChange

    isin = "INE123A01010"
    rows = [("OLDCO", day, 1000.0) for day in range(1, 5)]
    rows += [("NEWCO", 5, 1000.0), ("NEWCO", 6, 1000.0), ("NEWCO", 7, 100.0), ("NEWCO", 8, 100.0)]
    for symbol, day, price in rows:
        session.add(
            DailyPrice(
                symbol=symbol, date=date(2024, 11, day), isin=isin, open=price, high=price,
                low=price, close=price, prev_close=price, volume=1000,
            )
        )  # fmt: skip
    session.add(
        SymbolChange(old_symbol="OLDCO", new_symbol="NEWCO", effective_date=date(2024, 11, 5))
    )
    _add_factor(session, "NEWCO", date(2024, 11, 7), 0.1)

    levels = our_levels(session, date(2024, 11, 10))

    assert "OLDCO" not in levels  # joined into the current name
    assert levels["NEWCO"] == (100.0, 100.0)
