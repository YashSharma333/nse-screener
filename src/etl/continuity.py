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
from datetime import timedelta
from pathlib import Path
from typing import Any

import pandas as pd
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from config import settings
from src.common.db import use_session
from src.db.models import AdjFactor, DailyPrice

logger = logging.getLogger(__name__)

REPORT_COLUMNS = ["symbol", "date", "factor", "prior_close", "close", "adjusted_return"]
MAX_DAYS_TO_EX_DAY = 5  # the ex-day row must be within this many days after the event date


def ex_day_moves(prices: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    """The adjusted return across each event's ex-day.

    ``prices`` needs ``symbol, date, close`` (raw); ``events`` needs ``symbol, date, factor``
    (the applied events). The ex-day is the first stored trading day on
    or after the event date; the previous close is the stored row before it. Events with no row
    on either side are left out.
    """
    if events.empty or prices.empty:
        return pd.DataFrame(columns=REPORT_COLUMNS)
    frame = prices[["symbol", "date", "close"]].copy()
    frame["date"] = pd.to_datetime(frame["date"])
    frame = frame.sort_values(["symbol", "date"]).reset_index(drop=True)
    frame["prior_close"] = frame.groupby("symbol")["close"].shift(1)

    wanted = events[["symbol", "date", "factor"]].copy()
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


PRICE_COLUMNS = ["symbol", "date", "close", "series"]
_PRICE_FIELDS = (DailyPrice.symbol, DailyPrice.date, DailyPrice.close, DailyPrice.series)


def _events_and_prices(session: Session) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The applied events and the stored closes (with series) that the check looks at.

    Not the whole history: only the rows around each event (``_rows_around``), plus the one
    previous row of an ex-day that has none in its window (``_missing_prior_rows``). Those are
    every row ``ex_day_moves`` uses, so the answer equals reading everything, at a fraction of
    the memory (the full read took 7 minutes and over 1 GB of swap on the 1 GB server).
    """
    event_rows = session.execute(select(AdjFactor.symbol, AdjFactor.date, AdjFactor.factor)).all()
    events = pd.DataFrame(event_rows, columns=["symbol", "date", "factor"])
    events = events.astype({"symbol": "str", "factor": float})
    prices = _rows_around(session, events)
    prices = pd.concat([prices, _missing_prior_rows(session, prices, events)], ignore_index=True)
    prices = prices.drop_duplicates(["symbol", "date"]).sort_values(["symbol", "date"])
    prices["close"] = prices["close"].astype(float)
    return events, prices.reset_index(drop=True)


def _frame(rows: list[Any]) -> pd.DataFrame:
    """Price rows as a frame. Text columns get a fixed type: pandas infers another one for an
    empty frame, and the merges need the same type on both sides."""
    return pd.DataFrame(rows, columns=PRICE_COLUMNS).astype({"symbol": "str", "series": "str"})


def _rows_around(session: Session, events: pd.DataFrame) -> pd.DataFrame:
    """Stored rows from ``CONTINUITY_LOOKBACK_DAYS`` before each event to ``MAX_DAYS_TO_EX_DAY``
    after it, read in groups of ``CONTINUITY_EVENTS_PER_QUERY`` events (uses the (symbol, date)
    key). Windows of one stock may overlap; the duplicates are dropped."""
    spans = list(events[["symbol", "date"]].drop_duplicates().itertuples(index=False, name=None))
    before = timedelta(days=settings.CONTINUITY_LOOKBACK_DAYS)
    after = timedelta(days=MAX_DAYS_TO_EX_DAY)
    step = settings.CONTINUITY_EVENTS_PER_QUERY
    rows: list[Any] = []
    for i in range(0, len(spans), step):
        windows = [
            and_(DailyPrice.symbol == symbol, DailyPrice.date.between(day - before, day + after))
            for symbol, day in spans[i : i + step]
        ]
        rows.extend(session.execute(select(*_PRICE_FIELDS).where(or_(*windows))).all())
    return _frame(rows).drop_duplicates(["symbol", "date"])


def _missing_prior_rows(
    session: Session, prices: pd.DataFrame, events: pd.DataFrame
) -> pd.DataFrame:
    """For each ex-day with no earlier stored row inside its own window, that stock's one
    previous stored row (any distance back; none for a first trading day). Rare: long
    suspensions. A row from another event's window is not trusted, because rows between the
    two windows were not read."""
    if prices.empty or events.empty:
        return _frame([])
    days = prices[["symbol", "date"]].assign(day=pd.to_datetime(prices["date"])).sort_values("day")
    wanted = events[["symbol", "date"]].assign(event_day=pd.to_datetime(events["date"]))
    ex = pd.merge_asof(
        wanted.sort_values("event_day"),
        days[["symbol", "day"]].rename(columns={"day": "ex_day"}),
        left_on="event_day",
        right_on="ex_day",
        by="symbol",
        direction="forward",
        tolerance=pd.Timedelta(days=MAX_DAYS_TO_EX_DAY),
    ).dropna(subset=["ex_day"])
    prior = pd.merge_asof(
        ex.sort_values("ex_day"),
        days[["symbol", "day"]].rename(columns={"day": "prior_day"}),
        left_on="ex_day",
        right_on="prior_day",
        by="symbol",
        direction="backward",
        allow_exact_matches=False,
    )
    window_start = prior["event_day"] - pd.Timedelta(days=settings.CONTINUITY_LOOKBACK_DAYS)
    lost = prior[prior["prior_day"].isna() | (prior["prior_day"] < window_start)]
    rows: list[Any] = []
    for symbol, ex_day in lost[["symbol", "ex_day"]].drop_duplicates().itertuples(index=False):
        query = (
            select(*_PRICE_FIELDS)
            .where(DailyPrice.symbol == symbol, DailyPrice.date < ex_day.date())
            .order_by(DailyPrice.date.desc())
            .limit(1)
        )
        rows.extend(session.execute(query).all())
    if len(lost):
        logger.info("Continuity: read the previous row separately for %d ex-days", len(lost))
    return _frame(rows)


def continuity_suspects(session: Session) -> tuple[pd.DataFrame, int]:
    """The applied events whose adjusted ex-day move is too big, and how many events were checked.

    Reads only the stored closes around each event (``_events_and_prices``). Nothing is changed.
    """
    events, prices = _events_and_prices(session)
    return find_discontinuities(ex_day_moves(prices, events)), len(events)


def continuity_by_series(session: Session) -> pd.DataFrame:
    """How many applied events pass the continuity check, per series (EQ, BE, SM ...).

    Columns: ``series, events, flagged, pass_pct``. An event is flagged when its adjusted ex-day
    move is above ``CONTINUITY_MAX_MOVE``. The series is the one stored on the ex-day row.
    Read-only. Why by series: a bad factor can hide in a small series (SM, BE) that the
    total hides.
    """
    events, prices = _events_and_prices(session)
    moves = ex_day_moves(prices, events)
    if moves.empty:
        return pd.DataFrame(columns=["series", "events", "flagged", "pass_pct"])
    ex_rows = prices[["symbol", "date", "series"]].rename(columns={"date": "ex_date"})
    moves = moves.merge(ex_rows, left_on=["symbol", "date"], right_on=["symbol", "ex_date"])
    moves["flagged"] = moves["adjusted_return"].abs() > settings.CONTINUITY_MAX_MOVE
    table = moves.groupby("series").agg(events=("flagged", "size"), flagged=("flagged", "sum"))
    table["pass_pct"] = (100 * (1 - table["flagged"] / table["events"])).round(1)
    return table.reset_index()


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
