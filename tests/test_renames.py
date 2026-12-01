"""
Tests for Symbol Renames and Read-Time Continuity (Task D8)
===========================================================
Tests rename chains, cycle detection, blank company filtering, ISIN verification,
and read-only continuity price querying. All tests run offline with SQLite.
"""

from __future__ import annotations

from collections.abc import Generator
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session, sessionmaker

from src.db.models import Base, DailyPrice, SymbolChange
from src.ingestion.corporate_actions import parse_symbol_changes
from src.ingestion.renames import (
    build_rename_chains,
    family,
    load_chains_from_db,
    load_renames,
)


@pytest.fixture
def sqlite_session() -> Generator[Session, None, None]:
    """Provide an isolated in-memory SQLite database session."""
    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()


def test_chain_a_b_c() -> None:
    """A renamed B on 2019-01-01, B renamed C on 2021-01-01: every name leads to C, and C's
    former names are A then B (oldest first)."""
    changes = [
        {"old_symbol": "A", "new_symbol": "B", "effective_date": date(2019, 1, 1)},
        {"old_symbol": "B", "new_symbol": "C", "effective_date": date(2021, 1, 1)},
    ]
    chains = build_rename_chains(changes)

    assert chains.get_current("A") == "C"
    assert chains.get_current("B") == "C"
    assert chains.get_current("C") == "C"

    # Former names of the latest symbol (oldest first)
    assert chains.get_former("C") == ["A", "B"]
    assert chains.get_former("B") == ["A"]
    assert chains.get_former("A") == []


def test_blank_company_rows_ignored() -> None:
    """Rows with a blank or whitespace company name (bonds/debentures) are ignored."""
    csv_data = (
        "NAME OF THE COMPANY,OLD SYMBOL,NEW SYMBOL,EFFECTIVE DATE\n"
        " ,BONDA,BONDB,01-JAN-2020\n"
        "   ,DEBA,DEBB,01-JAN-2020\n"
        "Tata Global Beverages Limited,TATAGLOBAL,TATACONSUM,10-FEB-2020\n"
    )
    records = parse_symbol_changes(csv_data.encode()).to_dict("records")
    assert len(records) == 1
    assert records[0]["old_symbol"] == "TATAGLOBAL"
    assert records[0]["new_symbol"] == "TATACONSUM"


def test_same_old_and_new_symbol_rows_ignored() -> None:
    """NSE lists some re-listings with old == new; that is not a rename."""
    csv_data = (
        "NAME OF THE COMPANY,OLD SYMBOL,NEW SYMBOL,EFFECTIVE DATE\n"
        "Interise Trust,INTERISE,INTERISE,12-NOV-2024\n"
        "Tata Global Beverages Limited,TATAGLOBAL,TATACONSUM,10-FEB-2020\n"
    )
    frame = parse_symbol_changes(csv_data.encode())
    assert list(frame.old_symbol) == ["TATAGLOBAL"]


def test_family_holds_every_name_of_one_stock() -> None:
    """family() = the symbol, its current name and all earlier names, from any starting name."""
    chains = build_rename_chains(
        [
            {"old_symbol": "A", "new_symbol": "B", "effective_date": date(2019, 1, 1)},
            {"old_symbol": "B", "new_symbol": "C", "effective_date": date(2020, 1, 1)},
        ]
    )
    assert family("a", chains) == {"A", "B", "C"}
    assert family("B", chains) == {"A", "B", "C"}
    assert family("C", chains) == {"A", "B", "C"}
    assert family("ZZZ", chains) == {"ZZZ"}  # never renamed


def test_cycle_raises_clear_error() -> None:
    """Cyclic rename (A -> B -> A) raises a clear ValueError instead of looping."""
    cyclic_changes = [
        {"old_symbol": "A", "new_symbol": "B", "effective_date": date(2019, 1, 1)},
        {"old_symbol": "B", "new_symbol": "A", "effective_date": date(2020, 1, 1)},
    ]
    with pytest.raises(ValueError, match="Cycle detected in symbol rename chain"):
        build_rename_chains(cyclic_changes)


def test_no_rename_returns_same_symbol() -> None:
    """A symbol that was never renamed is its own current name and has no former names."""
    chains = build_rename_chains([])
    assert chains.get_current("INFY") == "INFY"
    assert chains.get_former("INFY") == []


def test_load_renames_idempotent(sqlite_session: Session, serve_nse_file) -> None:
    """Running load_renames multiple times produces identical state without duplicates."""
    csv_data = (
        "NAME OF THE COMPANY,OLD SYMBOL,NEW SYMBOL,EFFECTIVE DATE\n"
        "Tata Global Beverages Limited,TATAGLOBAL,TATACONSUM,10-FEB-2020\n"
        "Cadila Healthcare Limited,CADILAHC,ZYDUSLIFE,07-MAR-2022\n"
    )
    serve_nse_file(csv_data)
    _add_price(sqlite_session, "TATACONSUM")
    _add_price(sqlite_session, "ZYDUSLIFE")
    count1 = load_renames(session=sqlite_session)
    assert count1 == 2
    assert len(sqlite_session.scalars(select(SymbolChange)).all()) == 2

    # Rerun
    count2 = load_renames(session=sqlite_session)
    assert count2 == 2
    assert len(sqlite_session.scalars(select(SymbolChange)).all()) == 2


def _add_price(session: Session, symbol: str) -> None:
    """One stored price row, so the symbol counts as a stock we hold."""
    session.add(
        DailyPrice(
            symbol=symbol, date=date(2024, 1, 2), series="EQ", close=Decimal("100"), volume=1
        )
    )
    session.flush()


def test_fund_renames_are_not_stored(sqlite_session: Session, serve_nse_file) -> None:
    """symbolchange.csv has no ISIN, so a rename is kept only if we hold one of its symbols.

    ETFs were removed from the database; without this their renames would come back on
    every daily update.
    """
    csv_data = (
        "NAME OF THE COMPANY,OLD SYMBOL,NEW SYMBOL,EFFECTIVE DATE\n"
        "Tata Global Beverages Limited,TATAGLOBAL,TATACONSUM,10-FEB-2020\n"
        "Axis Gold ETF,AXISGOLD,GOLDAXIS,07-MAR-2022\n"
    )
    serve_nse_file(csv_data)
    _add_price(sqlite_session, "TATACONSUM")

    assert load_renames(session=sqlite_session) == 1
    stored = sqlite_session.scalars(select(SymbolChange.old_symbol)).all()
    assert stored == ["TATAGLOBAL"]


# --- one continuous series per renamed stock (CL-39) -------------------------------------------


def _rows(symbol: str, days: list[date], isin: str, close: float = 100.0) -> list[dict]:
    return [{"symbol": symbol, "date": d, "isin": isin, "close": close} for d in days]


def test_a_renamed_stock_becomes_one_series_under_its_current_name() -> None:
    """ICICIPRULI -> ICICILIFE (same ISIN): the rows join under ICICILIFE, in date order."""
    import pandas as pd

    from src.ingestion.renames import canonical_symbol_map, with_current_symbols

    chains = build_rename_chains(
        [
            {
                "old_symbol": "ICICIPRULI",
                "new_symbol": "ICICILIFE",
                "effective_date": date(2026, 10, 23),
            }
        ]
    )
    old = _rows("ICICIPRULI", [date(2026, 10, 21), date(2026, 10, 22)], "INE726G01019")
    new = _rows("ICICILIFE", [date(2026, 10, 23)], "INE726G01019")
    other = _rows("TCS", [date(2026, 10, 22)], "INE467B01029")
    prices = pd.DataFrame(new + other + old)
    mapping = canonical_symbol_map(
        chains, {"ICICIPRULI": "INE726G01019", "ICICILIFE": "INE726G01019"}
    )

    joined = with_current_symbols(prices, mapping, chains)

    assert mapping == {"ICICIPRULI": "ICICILIFE"}
    life = joined[joined["symbol"] == "ICICILIFE"]
    assert list(life["date"]) == [date(2026, 10, 21), date(2026, 10, 22), date(2026, 10, 23)]
    assert set(joined["symbol"]) == {"ICICILIFE", "TCS"}
    assert list(prices["symbol"]) == ["ICICILIFE", "TCS", "ICICIPRULI", "ICICIPRULI"]  # input kept


def test_the_issuer_code_decides_and_a_new_isin_suffix_is_the_same_company(caplog) -> None:
    """NIITTECH -> COFORGE changed ISIN INE591G01017 -> ...025 (face value), same issuer
    INE591G. A rename to another issuer is not joined, and the log says why."""
    from src.ingestion.renames import canonical_symbol_map

    chains = build_rename_chains(
        [
            {
                "old_symbol": "NIITTECH",
                "new_symbol": "COFORGE",
                "effective_date": date(2020, 8, 20),
            },
            {"old_symbol": "ODD", "new_symbol": "OTHERCO", "effective_date": date(2021, 1, 4)},
            {"old_symbol": "NOISIN", "new_symbol": "NEWNAME", "effective_date": date(2022, 1, 4)},
        ]
    )
    isins = {
        "NIITTECH": "INE591G01017",
        "COFORGE": "INE591G01025",
        "ODD": "INE111A01011",
        "OTHERCO": "INE999Z01011",
        "NOISIN": None,  # has rows, but none with an ISIN
        "NEWNAME": "INE555B01011",
    }

    assert canonical_symbol_map(chains, isins) == {"NIITTECH": "COFORGE"}
    assert "ODD -> OTHERCO" in caplog.text and "NOISIN -> NEWNAME" in caplog.text


def test_a_chain_of_renames_joins_every_name_under_the_last(caplog) -> None:
    import pandas as pd

    from src.ingestion.renames import canonical_symbol_map, with_current_symbols

    chains = build_rename_chains(
        [
            {"old_symbol": "A", "new_symbol": "B", "effective_date": date(2019, 1, 1)},
            {"old_symbol": "B", "new_symbol": "C", "effective_date": date(2021, 1, 1)},
        ]
    )
    isin = "INE000A01011"
    mapping = canonical_symbol_map(chains, {"A": isin, "B": isin, "C": isin})
    prices = pd.DataFrame(
        _rows("A", [date(2018, 12, 31)], isin)
        + _rows("B", [date(2019, 1, 1), date(2020, 12, 31)], isin, close=1.0)
        + _rows("C", [date(2021, 1, 1)], isin)
        + _rows("B", [date(2021, 1, 1)], isin, close=2.0)  # both names on one date
    )

    joined = with_current_symbols(prices, mapping, chains)

    assert mapping == {"A": "C", "B": "C"}
    assert list(joined["symbol"].unique()) == ["C"]
    assert list(joined["date"]) == [
        date(2018, 12, 31), date(2019, 1, 1), date(2020, 12, 31), date(2021, 1, 1),
    ]  # fmt: skip
    assert joined["close"].iloc[-1] == 100.0  # the later name (C) wins on the shared date
    assert "1 row(s) on dates where two names of one stock both have a row" in caplog.text


def test_no_renames_leave_the_table_unchanged() -> None:
    import pandas as pd

    from src.ingestion.renames import with_current_symbols

    prices = pd.DataFrame(_rows("TCS", [date(2024, 1, 1)], "INE467B01029"))
    joined = with_current_symbols(prices, {}, build_rename_chains([]))
    pd.testing.assert_frame_equal(joined, prices)


def test_a_rename_with_no_rows_under_one_name_is_skipped_without_a_warning(caplog) -> None:
    """The cache reads only recent years: an old name with no rows there has nothing to join."""
    from src.ingestion.renames import canonical_symbol_map

    chains = build_rename_chains(
        [{"old_symbol": "ZEETELE", "new_symbol": "ZEEL", "effective_date": date(2006, 1, 1)}]
    )
    assert canonical_symbol_map(chains, {"ZEEL": "INE256A01028"}) == {}
    assert "not joined" not in caplog.text


# ---------------------------------------------------------------------------
# Renames that NSE's symbolchange.csv does not list, found by the shared ISIN
# ---------------------------------------------------------------------------
HEADER_ONLY = "NAME OF THE COMPANY,OLD SYMBOL,NEW SYMBOL,EFFECTIVE DATE\n"


def _add_run(
    session: Session, symbol: str, isin: str | None, first: date, last: date, series: str = "EQ"
) -> None:
    """Two stored price rows (the first and last day of a symbol's run) under one ISIN."""
    for day in (first, last):
        session.add(
            DailyPrice(
                symbol=symbol,
                date=day,
                series=series,
                isin=isin,
                close=Decimal("10"),
                volume=1,
            )
        )
    session.flush()


def _isin_links(session: Session) -> list[tuple[str, str, date]]:
    rows = session.scalars(select(SymbolChange)).all()
    return sorted((r.old_symbol, r.new_symbol, r.effective_date) for r in rows)


def test_a_symbol_that_continues_under_the_same_isin_is_a_rename(
    sqlite_session: Session, serve_nse_file
) -> None:
    """INTEGRA stopped on 2022-02-28 and ESSENTIA (same ISIN) began on 2022-03-07, but NSE's
    rename file lists nothing: the link must be stored, dated by the new name's first row."""
    serve_nse_file(HEADER_ONLY)
    _add_run(sqlite_session, "INTEGRA", "INE418N01035", date(2020, 1, 1), date(2022, 2, 28))
    _add_run(sqlite_session, "ESSENTIA", "INE418N01035", date(2022, 3, 7), date(2024, 1, 1))

    load_renames(session=sqlite_session)

    assert _isin_links(sqlite_session) == [("INTEGRA", "ESSENTIA", date(2022, 3, 7))]
    chains = load_chains_from_db(sqlite_session)
    assert chains.get_current("INTEGRA") == "ESSENTIA"


def test_a_rename_that_nse_already_lists_is_not_added_twice(
    sqlite_session: Session, serve_nse_file
) -> None:
    serve_nse_file(
        HEADER_ONLY + "Tata Global Beverages Limited,TATAGLOBAL,TATACONSUM,07-FEB-2020\n"
    )
    _add_run(sqlite_session, "TATAGLOBAL", "INE192A01025", date(2018, 1, 1), date(2020, 2, 6))
    _add_run(sqlite_session, "TATACONSUM", "INE192A01025", date(2020, 2, 7), date(2024, 1, 1))

    load_renames(session=sqlite_session)

    assert _isin_links(sqlite_session) == [("TATAGLOBAL", "TATACONSUM", date(2020, 2, 7))]


@pytest.mark.parametrize(
    ("old_last", "new_first", "isin"),
    [
        (date(2022, 3, 10), date(2022, 3, 7), "INE418N01035"),  # both names traded the same days
        (date(2022, 2, 28), date(2022, 6, 30), "INE418N01035"),  # a gap of months: not a rename
        (date(2022, 2, 28), date(2022, 3, 7), None),  # no ISIN to compare
        (date(2022, 2, 28), date(2022, 3, 7), "INF204K01E00"),  # a fund unit, not a share
    ],
)
def test_no_link_when_the_isin_evidence_is_not_clear(
    sqlite_session: Session, serve_nse_file, old_last: date, new_first: date, isin: str | None
) -> None:
    serve_nse_file(HEADER_ONLY)
    _add_run(sqlite_session, "OLDNAME", isin, date(2020, 1, 1), old_last)
    _add_run(sqlite_session, "NEWNAME", isin, new_first, date(2024, 1, 1))

    load_renames(session=sqlite_session)

    assert _isin_links(sqlite_session) == []


def test_a_chain_of_three_names_under_one_isin_links_each_step(
    sqlite_session: Session, serve_nse_file
) -> None:
    serve_nse_file(HEADER_ONLY)
    _add_run(sqlite_session, "AAA", "INE000A01010", date(2019, 1, 1), date(2020, 1, 31))
    _add_run(sqlite_session, "BBB", "INE000A01010", date(2020, 2, 3), date(2021, 5, 31))
    _add_run(sqlite_session, "CCC", "INE000A01010", date(2021, 6, 1), date(2024, 1, 1))

    load_renames(session=sqlite_session)

    assert _isin_links(sqlite_session) == [
        ("AAA", "BBB", date(2020, 2, 3)),
        ("BBB", "CCC", date(2021, 6, 1)),
    ]


def test_the_isin_links_are_stored_once_when_the_update_runs_again(
    sqlite_session: Session, serve_nse_file
) -> None:
    serve_nse_file(HEADER_ONLY)
    _add_run(sqlite_session, "INTEGRA", "INE418N01035", date(2020, 1, 1), date(2022, 2, 28))
    _add_run(sqlite_session, "ESSENTIA", "INE418N01035", date(2022, 3, 7), date(2024, 1, 1))

    load_renames(session=sqlite_session)
    load_renames(session=sqlite_session)

    assert len(_isin_links(sqlite_session)) == 1
