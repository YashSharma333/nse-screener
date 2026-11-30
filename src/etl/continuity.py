"""
Continuity check of the applied adjustment events (report only).
================================================================
Adjusted prices have no external answer key: NSE publishes no adjusted daily prices. What can be
checked is that after an event's factor is applied, the ex-day move looks like a normal day. A
2:1 split with factor 0.5 must leave the ADJUSTED price flat across the ex-date; if it still
jumps, the factor is wrong, the action never moved the price, or something else needs a look.

``adjusted return = close on the ex-day / (previous raw close x factor) - 1``. Other events of
the same stock cancel out of this ratio, because they scale both days equally. Needs no NSE data,
so it covers all ten years. Nothing is changed: the events listed are written to
``reports/adj_continuity.csv`` for the owner.
"""

from __future__ import annotations

import logging
from pathlib import Path

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from config import settings
from src.common.db import use_session
from src.db.models import AdjFactor, DailyPrice

logger = logging.getLogger(__name__)

REPORT_COLUMNS = ["symbol", "date", "factor", "prior_close", "close", "adjusted_return"]
MAX_DAYS_TO_EX_DAY = 5  # the ex-day row must be within this many days after the event date


def ex_day_moves(prices: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """The adjusted return across each event's ex-day.

    ``prices`` needs ``symbol, date, close`` (raw); ``events`` needs ``symbol, date, factor,
    ratio_kind`` (only ``material`` events count). The ex-day is the first stored trading day on
    or after the event date; the previous close is the stored row before it. Events with no row
    on either side are left out.
    """
    material = events[events["ratio_kind"] == "material"]
    if material.empty or prices.empty:
        return pd.DataFrame(columns=REPORT_COLUMNS)
    frame = prices[["symbol", "date", "close"]].copy()
    frame["date"] = pd.to_datetime(frame["date"])
    frame = frame.sort_values(["symbol", "date"]).reset_index(drop=True)
    frame["prior_close"] = frame.groupby("symbol")["close"].shift(1)

    wanted = material[["symbol", "date", "factor"]].copy()
    wanted["event_date"] = pd.to_datetime(wanted["date"])
    merged = pd.merge_asof(
        wanted.sort_values("event_date"),
        frame.rename(columns={"date": "ex_day"}).sort_values("ex_day"),
        left_on="event_date",
        right_on="ex_day",
        by="symbol",
        direction="forward",
        tolerance=pd.Timedelta(days=MAX_DAYS_TO_EX_DAY),
    ).dropna(subset=["ex_day", "prior_close"])
    merged["adjusted_return"] = merged["close"] / (merged["prior_close"] * merged["factor"]) - 1
    result = merged.assign(date=merged["ex_day"].dt.date)[REPORT_COLUMNS]
    return result.sort_values(["symbol", "date"]).reset_index(drop=True)


def find_discontinuities(moves: pd.DataFrame) -> pd.DataFrame:
    """The events whose adjusted ex-day move is bigger than ``CONTINUITY_MAX_MOVE`` either way."""
    big = moves["adjusted_return"].abs() > settings.CONTINUITY_MAX_MOVE
    return moves[big].reset_index(drop=True)


def continuity_suspects(session: Session) -> tuple[pd.DataFrame, int]:
    """The applied events whose adjusted ex-day move is too big, and how many events were checked.

    Reads only the stored closes of the stocks that have events. Nothing is changed.
    """
    event_rows = session.execute(
        select(AdjFactor.symbol, AdjFactor.date, AdjFactor.factor, AdjFactor.ratio_kind)
    ).all()
    events = pd.DataFrame(event_rows, columns=["symbol", "date", "factor", "ratio_kind"])
    events["factor"] = events["factor"].astype(float)
    symbols = events["symbol"].unique().tolist()
    price_rows = (
        session.execute(
            select(DailyPrice.symbol, DailyPrice.date, DailyPrice.close).where(
                DailyPrice.symbol.in_(symbols)
            )
        ).all()
        if symbols
        else []
    )
    prices = pd.DataFrame(price_rows, columns=["symbol", "date", "close"])
    prices["close"] = prices["close"].astype(float)
    return find_discontinuities(ex_day_moves(prices, events)), len(events)


def write_continuity_report(session: Session | None = None, path: Path | None = None) -> int:
    """Check every applied event and write the odd ones to ``reports/adj_continuity.csv``.

    Returns how many events are listed. Report only: nothing is changed.
    """
    with use_session(session) as s:
        flagged, checked = continuity_suspects(s)

    target = path or (settings.REPORTS_DIR / "adj_continuity.csv")
    target.parent.mkdir(parents=True, exist_ok=True)
    flagged.to_csv(target, index=False)
    logger.info("Continuity report: %d of %d events listed (%s)", len(flagged), checked, target)
    return len(flagged)
