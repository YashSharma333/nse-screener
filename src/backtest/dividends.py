"""Cash dividends per share, read from NSE's corporate-action text (issue #183).

Prices are adjusted for capital events only (decision 8), so a backtest credits each cash dividend
to a position held over the ex-date. NSE gives the amount only inside the ``subject`` text
("Dividend - Rs 5 Per Share"), in hundreds of spellings, and the ``DIVIDEND`` action type also
holds bond interest and REIT/InvIT distributions ("Interest Payment", "Distribution - Rs 3 Per
Unit"). Those are not stock dividends: they are counted as ``ignored``, not credited. A dividend
whose amount cannot be read is counted as ``unparsed`` (never guessed), so a run record can say
how much was left out.

``load_dividends`` is the only database read of the backtester; the command line uses it and the
API never does (decision 19).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date
from typing import Literal

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from src.common.db import use_session
from src.db.models import AdjFactor, CorporateAction
from src.etl.adjusted_prices import cumulative_factors

DIVIDEND_ACTION_TYPE = "DIVIDEND"

# "Dividend - Rs 4/- Per Share", "Dividend Re 0.10 Per Sh", "Dividend Rs. 3.50 Per Equity Share".
_PER_SHARE = re.compile(
    r"dividend\W*?r[se]\.?\s*(\d+(?:\.\d+)?)(?:/-)?\s*per\s+(?:eq(?:uity)?\s+)?sh", re.IGNORECASE
)
# "Agm/Dividend-7.5%": a percent of the face value.
_PERCENT = re.compile(r"dividend\W*?(\d+(?:\.\d+)?)\s*%", re.IGNORECASE)
# REIT/InvIT units pay "per unit", never "per share".
_PER_UNIT = re.compile(r"per\s+unit", re.IGNORECASE)

Kind = Literal["amount", "percent", "ignored", "unparsed"]


@dataclass(frozen=True)
class DividendText:
    """What one ``subject`` text says: rupees per share, a percent of face value, or neither."""

    kind: Kind
    value: float


def read_dividend(subject: str) -> DividendText:
    """Read one corporate-action text.

    ``amount``: rupees per share (several dividends in one text add up). ``percent``: percent of
    the face value. ``ignored``: not a stock dividend (interest, a unit distribution).
    ``unparsed``: it names a dividend but gives no amount we can read.
    """
    amounts = [float(number) for number in _PER_SHARE.findall(subject)]
    if amounts:
        return DividendText("amount", sum(amounts))
    percent = _PERCENT.search(subject)
    if percent:
        return DividendText("percent", float(percent.group(1)))
    if _PER_UNIT.search(subject) or "dividend" not in subject.lower():
        return DividendText("ignored", 0.0)
    return DividendText("unparsed", 0.0)


@dataclass(frozen=True)
class Dividends:
    """The credit-able dividends and how many rows were left out, and why."""

    rows: pd.DataFrame  # symbol, ex_date (date), amount (rupees per adjusted share)
    unparsed: int  # dividend rows with no readable amount (or a percent without a face value)
    ignored: int  # DIVIDEND-typed rows that are not stock dividends (interest, distributions)
    absorbed: int = 0  # dividend rows skipped because an adj_factor exists on the same ex_date


def _apply_adj_factors(
    seen: dict[tuple[str, date], set[float]],
    factors_by_symbol: dict[str, list[tuple[date, float]]],
) -> tuple[list[tuple[str, date, float]], int]:
    """Skip ex-dates already absorbed by an adj_factor and scale the rest to adjusted shares."""
    rows: list[tuple[str, date, float]] = []
    absorbed = 0
    for (symbol, ex_date), amounts in sorted(seen.items()):
        events = factors_by_symbol.get(symbol, [])
        if any(event_date == ex_date for event_date, _ in events):
            absorbed += 1
            continue
        amount = sum(amounts)
        if events:
            events_df = pd.DataFrame(events, columns=["date", "factor"])
            factor = float(cumulative_factors([ex_date], events_df)[0])
            amount = round(amount * factor, 6)
        rows.append((symbol, ex_date, amount))
    return rows, absorbed


def load_dividends(session: Session | None = None) -> Dividends:
    """Every readable cash dividend scaled to the adjusted share basis.

    One row per symbol and ex-date; amounts of different dividends on the same day are added
    (final plus special), while the same amount listed twice on one day (the AGM and plain
    wording of one dividend) counts once. Rows whose ``(symbol, ex_date)`` already has an
    ``adj_factors`` entry are skipped (``absorbed``) to avoid double-counting extraordinary
    payouts already reflected in adjusted prices. Remaining amounts are multiplied by the
    cumulative backward adjustment factor of all events strictly after ``ex_date``, matching
    ``src.etl.adjusted_prices.cumulative_factors``.
    """
    with use_session(session) as db:
        found = db.execute(
            select(
                CorporateAction.symbol,
                CorporateAction.ex_date,
                CorporateAction.subject,
                CorporateAction.face_value,
            ).where(CorporateAction.action_type == DIVIDEND_ACTION_TYPE)
        ).all()
        factor_rows = db.execute(select(AdjFactor.symbol, AdjFactor.date, AdjFactor.factor)).all()
    unparsed = ignored = 0
    seen: dict[tuple[str, date], set[float]] = {}
    for symbol, ex_date, subject, face_value in found:
        text = read_dividend(subject)
        amount: float | None = None
        if text.kind == "amount":
            amount = text.value
        elif text.kind == "percent" and face_value is not None:
            amount = round(float(face_value) * text.value / 100.0, 6)
        elif text.kind == "ignored":
            ignored += 1
            continue
        else:  # unparsed, or a percent without a face value
            unparsed += 1
            continue
        if amount > 0:
            seen.setdefault((symbol, ex_date), set()).add(round(amount, 6))
    factors_by_symbol: dict[str, list[tuple[date, float]]] = {}
    for symbol, event_date, factor in factor_rows:
        factors_by_symbol.setdefault(str(symbol), []).append((event_date, float(factor)))
    scaled, absorbed = _apply_adj_factors(seen, factors_by_symbol)
    table = pd.DataFrame(scaled, columns=["symbol", "ex_date", "amount"])
    return Dividends(rows=table, unparsed=unparsed, ignored=ignored, absorbed=absorbed)
