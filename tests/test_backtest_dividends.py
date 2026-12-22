"""Dividend amounts from NSE's corporate-action text (P5, task 1).

The wordings below are the real shapes found in the ``corporate_actions`` table on 17 Dec 2026
(``action_type = 'DIVIDEND'``, 15,331 rows, 746 shapes once numbers are blanked); the numbers are
made up. Bond interest and REIT/InvIT distributions also carry that type: they are not stock
dividends and must not be credited.
"""

from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from src.backtest.dividends import Dividends, DividendText, load_dividends, read_dividend
from src.db.models import AdjFactor, Base, CorporateAction


@pytest.mark.parametrize(
    ("subject", "amount"),
    [
        ("Dividend - Rs 5 Per Share", 5.0),
        ("Dividend - Re 1 Per Share", 1.0),
        ("Interim Dividend - Rs 1.50 Per Share", 1.5),
        ("Annual General Meeting/Dividend - Rs 5.50 Per Share", 5.5),
        ("Annual General Meeting/Dividend- Rs 15 Per Share", 15.0),
        ("Annual General Meeting/Dividend - Rs 4/- Per Share", 4.0),
        ("Annual General Meeting/Dividend Re 0.10 Per Share", 0.1),
        ("Annual General Meeting/ Dividend - Rs 1.50 Per Share", 1.5),
        ("Interim Dividend - Rs 2.85 Per Sh", 2.85),
        ("Dividend- Rs 1.60 Per Share", 1.6),
        ("Interim Dividend Rs 3/- Per Share (Purpose Revised)", 3.0),
        ("Dividend Rs 25 Per Eq Sh", 25.0),
        ("Annual General Meeting/Dividend - Rs 2 Per Equity Share", 2.0),
        ("DIVIDEND - RS 0.325 PER SHARE", 0.325),
        ("Special Dividend - Rs 110 Per Share", 110.0),
        ("Dividend Rs. 3.50 Per Share", 3.5),
        # two dividends in one text add up
        (
            "Annual General Meeting/Dividend - Rs 4.50 Per Share"
            "/Special Dividend - Rs 1.10 Per Share",
            5.6,
        ),
        ("Dividend - Rs 50 Per Share/Special Dividend - Rs 19 Per Share", 69.0),
    ],
)
def test_a_per_share_dividend_gives_its_amount(subject: str, amount: float) -> None:
    assert read_dividend(subject) == DividendText("amount", pytest.approx(amount))


@pytest.mark.parametrize(
    ("subject", "percent"),
    [("Agm/Dividend-7.5%", 7.5), ("Agm/Dividend - 15%", 15.0)],
)
def test_a_percent_dividend_is_a_percent_of_face_value(subject: str, percent: float) -> None:
    assert read_dividend(subject) == DividendText("percent", pytest.approx(percent))


@pytest.mark.parametrize(
    "subject",
    [
        "Interest Payment",
        "Distribution",
        "Distribution - Rs 3.51 Per Unit",
        "Distribution - Rs 3 Per Unit Consists Of Interest- Rs 1.78 Per Unit"
        "/Total Dividend - Re 0.45 Per Unit",
        "Interest Amount - Rs 1.20 Per Unit/ Return On Capital - Rs 1.20 Per Unit",
        "First Distribution - Interest Payment Rs 2.95 Per Unit"
        "/ Return Of Capital Re 1.86 Per Unit",
        "Dividend - Rs 1.25 Per Unit/Interst Amount - Rs 0.646 Per Unit",
    ],
)
def test_interest_and_unit_distributions_are_not_stock_dividends(subject: str) -> None:
    assert read_dividend(subject) == DividendText("ignored", 0.0)


@pytest.mark.parametrize(
    "subject", ["Interim Dividend", "Dividend", "Annual General Meeting/Dividend"]
)
def test_a_dividend_without_an_amount_is_unparsed(subject: str) -> None:
    assert read_dividend(subject) == DividendText("unparsed", 0.0)


def test_a_zero_amount_is_a_zero_dividend() -> None:
    assert read_dividend("Annual General Meeting/ Dividend - Re 0.0 Per Share") == DividendText(
        "amount", 0.0
    )


@pytest.fixture
def session():
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        yield db


def _add(
    session: Session,
    symbol: str,
    ex_date: date,
    subject: str,
    *,
    action_type: str = "DIVIDEND",
    face_value: float | None = 10.0,
) -> None:
    session.add(
        CorporateAction(
            symbol=symbol,
            ex_date=ex_date,
            series="EQ",
            action_type=action_type,
            part_no=0,
            subject=subject,
            subject_hash=f"{symbol}-{ex_date}-{subject}",
            face_value=face_value,
            parse_status="info",  # how the downloader stores dividends: no price factor
        )
    )
    session.flush()


def test_load_dividends_gives_rupees_per_share_by_symbol_and_ex_date(session: Session) -> None:
    _add(session, "AAA", date(2026, 3, 5), "Dividend - Rs 5 Per Share")
    _add(session, "BBB", date(2026, 3, 6), "Interim Dividend - Re 1 Per Share")
    result = load_dividends(session)
    assert isinstance(result, Dividends)
    assert list(result.rows.columns) == ["symbol", "ex_date", "amount"]
    assert sorted(result.rows.itertuples(index=False, name=None)) == [
        ("AAA", date(2026, 3, 5), 5.0),
        ("BBB", date(2026, 3, 6), 1.0),
    ]
    assert (result.unparsed, result.ignored) == (0, 0)


def test_load_dividends_counts_unparsed_and_ignored_separately(session: Session) -> None:
    _add(session, "AAA", date(2026, 3, 5), "Dividend - Rs 5 Per Share")
    _add(session, "BBB", date(2026, 3, 6), "Interim Dividend")  # no amount
    _add(session, "CCC", date(2026, 3, 7), "Interest Payment")  # bond interest
    result = load_dividends(session)
    assert len(result.rows) == 1
    assert (result.unparsed, result.ignored) == (1, 1)


def test_load_dividends_ignores_other_action_types(session: Session) -> None:
    _add(session, "AAA", date(2026, 3, 5), "Bonus 1:1", action_type="BONUS")
    _add(session, "BBB", date(2026, 3, 6), "Dividend - Rs 5 Per Share")
    assert list(load_dividends(session).rows["symbol"]) == ["BBB"]


def test_a_percent_dividend_uses_the_face_value(session: Session) -> None:
    _add(session, "AAA", date(2026, 3, 5), "Agm/Dividend - 15%", face_value=10.0)
    _add(session, "BBB", date(2026, 3, 6), "Agm/Dividend - 15%", face_value=None)
    result = load_dividends(session)
    assert list(result.rows.itertuples(index=False, name=None)) == [("AAA", date(2026, 3, 5), 1.5)]
    assert result.unparsed == 1  # no face value: cannot turn the percent into rupees


def test_the_same_dividend_listed_twice_counts_once_but_two_different_ones_add(
    session: Session,
) -> None:
    _add(session, "AAA", date(2026, 3, 5), "Dividend - Rs 5 Per Share")
    _add(session, "AAA", date(2026, 3, 5), "Annual General Meeting/Dividend - Rs 5 Per Share")
    _add(session, "BBB", date(2026, 3, 5), "Dividend - Rs 5 Per Share")
    _add(session, "BBB", date(2026, 3, 5), "Special Dividend - Rs 2 Per Share")
    amounts = {
        row.symbol: row.amount for row in load_dividends(session).rows.itertuples(index=False)
    }
    assert amounts == {"AAA": 5.0, "BBB": 7.0}


def test_a_zero_dividend_is_dropped(session: Session) -> None:
    _add(session, "AAA", date(2026, 3, 5), "Annual General Meeting/ Dividend - Re 0.0 Per Share")
    assert load_dividends(session).rows.empty


def test_dividend_is_scaled_by_future_adj_factors(session: Session) -> None:
    # A 10:1 split (factor 0.1) after ex_date increases adjusted share count 10x,
    # so the raw per-share cash dividend must be multiplied by 0.1 to match.
    _add(session, "AURUM", date(2020, 12, 23), "Interim Dividend - Rs 974 Per Share")
    session.add(AdjFactor(symbol="AURUM", date=date(2022, 5, 10), factor=0.1))
    session.flush()
    result = load_dividends(session)
    assert len(result.rows) == 1
    row = result.rows.iloc[0]
    assert row["symbol"] == "AURUM"
    assert row["ex_date"] == date(2020, 12, 23)
    assert row["amount"] == pytest.approx(97.4)


def test_dividend_on_same_date_as_adj_factor_is_skipped_to_avoid_double_count(
    session: Session,
) -> None:
    # When an adj_factor row exists on the exact (symbol, ex_date), the price drop
    # from the extraordinary payout is already absorbed into adjusted prices.
    _add(session, "AURUM", date(2020, 12, 23), "Special Dividend - Rs 974 Per Share")
    _add(session, "BBB", date(2021, 6, 15), "Dividend - Rs 5 Per Share")
    session.add(AdjFactor(symbol="AURUM", date=date(2020, 12, 23), factor=0.05))
    session.flush()
    result = load_dividends(session)
    assert list(result.rows["symbol"]) == ["BBB"]
    assert result.absorbed == 1
