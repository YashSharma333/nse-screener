"""
Gap flags: find stocks that may have an NSE action our download missed, then ask NSE by symbol.
=============================================================================================
Why: NSE's date-window corporate-actions download filters on ex-date, so an action that has only
a record date (a consolidation such as CCAVENUE's, a capital reduction) never reaches us, and
that stock's adjusted history is wrong. NSE's other query, by symbol, returns it.

How, in three small steps:

1. ``find_gap_flags``: a stock whose OPEN is ``JUMP_FLAG_GAP_PCT`` (20%) or more away from its
   previous CLOSE is flagged. A corporate action moves the price at the open, not during the day.
2. ``save_flags``: the flags are kept in ``jump_flags`` with a status.
3. ``lookup_flagged_symbols``: each flagged stock is asked about on NSE by symbol; what NSE lists
   is stored in ``corporate_actions`` (a missing ex-date is replaced by the record date).
   A flag where NSE lists nothing near the gap is news or a thin stock (``no_action``); it is
   asked again for a while, in case NSE lists the action late.

Nothing here changes a price. New actions take effect when adjusted prices are rebuilt.
"""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any, Protocol

import pandas as pd
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from config import settings
from src.common.db import use_session
from src.common.symbols import drop_funds
from src.db.models import CorporateAction, DailyPrice, JumpFlag
from src.ingestion.corporate_actions import (
    NSEDownloadError,
    NSEReportsDownloader,
    build_action_rows,
)
from src.ingestion.corporate_actions_parser import PRICE_ACTION_TYPES
from src.ingestion.corporate_actions_store import store_corporate_actions
from src.ingestion.renames import family, load_chains_from_db

logger = logging.getLogger(__name__)

STATUS_NEW = "new"
STATUS_FOUND = "found_action"
STATUS_NONE = "no_action"

# Actions that can move the price. Dividends, meetings and buybacks cannot.
MOVES_PRICE = set(PRICE_ACTION_TYPES) | {
    "RIGHTS",
    "DEMERGER",
    "MERGER",
    "ARRANGEMENT",
    "CAPITAL_REDUCTION",
}
FLAG_COLUMNS = ["symbol", "date", "prev_close", "open", "gap"]
SCAN_OVERLAP_DAYS = 40  # days read before a chunk, so its first day still has a previous close


class SymbolActionSource(Protocol):
    """Anything that can list the NSE actions of one stock (the real downloader or a test fake)."""

    def fetch_symbol_actions(self, symbol: str) -> list[dict[str, Any]]: ...


def find_gap_flags(prices: pd.DataFrame) -> pd.DataFrame:
    """Rows whose open is far from the same stock's previous close.

    ``prices`` has ``symbol, date, open, close`` (raw prices, any order). The previous close is
    taken inside each symbol, so one stock never compares against another. A gap is
    ``open / previous close - 1``; it is flagged when its size reaches ``JUMP_FLAG_GAP_PCT``.
    Previous closes below ``JUMP_FLAG_MIN_PRICE`` and rights-entitlement tickers are skipped.
    """
    frame = prices.sort_values(["symbol", "date"]).copy()
    frame["prev_close"] = frame.groupby("symbol")["close"].shift(1)
    frame["gap"] = frame["open"] / frame["prev_close"] - 1
    is_entitlement = frame["symbol"].str.contains(settings.JUMP_FLAG_SKIP_SYMBOL_REGEX, regex=True)
    # round(): -20.0% must count as 20%, but 64/80 - 1 is -0.19999999999999996 in floating point.
    big_gap = frame["gap"].abs().round(6) >= settings.JUMP_FLAG_GAP_PCT
    keep = big_gap & (frame["prev_close"] >= settings.JUMP_FLAG_MIN_PRICE) & ~is_entitlement
    return frame.loc[keep, FLAG_COLUMNS].reset_index(drop=True)


def read_prices(session: Session, start: date, end: date) -> pd.DataFrame:
    """Raw ``symbol, date, open, close`` of every stock from ``start`` to ``end`` (no funds)."""
    rows = session.execute(
        select(
            DailyPrice.symbol, DailyPrice.date, DailyPrice.open, DailyPrice.close, DailyPrice.isin
        ).where(DailyPrice.date >= start, DailyPrice.date <= end)
    ).all()
    frame = pd.DataFrame(rows, columns=["symbol", "date", "open", "close", "isin"])
    frame = drop_funds(frame)[["symbol", "date", "open", "close"]]
    return frame.astype({"open": float, "close": float})


def scan_for_flags(session: Session, start: date | None, today: date) -> pd.DataFrame:
    """Gap flags from ``start`` (default: the first stored day) to ``today``, a year at a time.

    A year at a time, so the first full scan never holds ten years of every stock in memory.
    """
    first = start or session.scalar(select(func.min(DailyPrice.date)))
    if first is None:
        return pd.DataFrame(columns=FLAG_COLUMNS)
    found = []
    chunk_start = first
    while chunk_start <= today:
        chunk_end = min(date(chunk_start.year, 12, 31), today)
        prices = read_prices(session, chunk_start - timedelta(days=SCAN_OVERLAP_DAYS), chunk_end)
        flags = find_gap_flags(prices)
        found.append(flags[flags["date"] >= chunk_start])
        chunk_start = chunk_end + timedelta(days=1)
    return pd.concat(found, ignore_index=True) if found else pd.DataFrame(columns=FLAG_COLUMNS)


def save_flags(session: Session, flags: pd.DataFrame) -> int:
    """Save flags not seen before (status ``new``). Known ones are kept. Returns the count."""
    if flags.empty:
        return 0
    known = set(
        session.execute(
            select(JumpFlag.symbol, JumpFlag.date).where(
                JumpFlag.date >= flags["date"].min(), JumpFlag.date <= flags["date"].max()
            )
        ).all()
    )
    added = 0
    for row in flags.itertuples():
        if (row.symbol, row.date) in known:
            continue
        session.add(
            JumpFlag(
                symbol=row.symbol,
                date=row.date,
                prev_close=float(row.prev_close),
                open=float(row.open),
                gap=float(row.gap),
                status=STATUS_NEW,
                check_count=0,
            )
        )
        added += 1
    session.flush()
    return added


def due_flags(session: Session, today: date) -> list[JumpFlag]:
    """Flags to ask NSE about now: new ones, and ``no_action`` ones due for another look."""
    recheck_before = datetime.combine(
        today - timedelta(days=settings.JUMP_FLAG_RECHECK_DAYS), datetime.max.time()
    )
    window_start = today - timedelta(days=settings.JUMP_FLAG_RECHECK_WINDOW_DAYS)
    due_again = (
        (JumpFlag.status == STATUS_NONE)
        & (JumpFlag.date >= window_start)
        & or_(JumpFlag.checked_at.is_(None), JumpFlag.checked_at <= recheck_before)
    )
    still_trying = (JumpFlag.status == STATUS_NEW) & (
        JumpFlag.check_count < settings.JUMP_FLAG_MAX_TRIES
    )
    stmt = select(JumpFlag).where(or_(still_trying, due_again))
    return list(session.scalars(stmt.order_by(JumpFlag.symbol, JumpFlag.date)))


def explains_gap(ex_date: date, gap_date: date) -> bool:
    """True when an action dated ``ex_date`` can explain a gap on ``gap_date`` (see settings)."""
    days_before_gap = (gap_date - ex_date).days
    return (
        -settings.JUMP_FLAG_MATCH_DAYS_AFTER
        <= days_before_gap
        <= settings.JUMP_FLAG_MATCH_DAYS_BEFORE
    )


def _price_moving_dates(rows: list[dict[str, Any]]) -> list[date]:
    """Ex-dates of the stored rows that can move the price."""
    return [row["ex_date"] for row in rows if row["action_type"] in MOVES_PRICE]


def mark_explained_flags(
    session: Session, flags: list[JumpFlag], fetched_at: datetime
) -> list[JumpFlag]:
    """Mark flags a stored price-moving action already explains; return the rest.

    Why: most gaps are the splits and bonuses we already have. Asking NSE about them would only
    repeat what is stored (and cost a call each), so only the unexplained gaps are looked up.
    An action counts under ANY name the stock has had: NSE files it under the name of the day it
    is published, so a gap on the old symbol is often explained by an action stored under the
    new one (MOTHERSUMI's bonus sits under MOTHERSON).
    """
    before = timedelta(days=settings.JUMP_FLAG_MATCH_DAYS_BEFORE)
    after = timedelta(days=settings.JUMP_FLAG_MATCH_DAYS_AFTER)
    chains = load_chains_from_db(session)
    unexplained = []
    for flag in flags:
        known = session.scalar(
            select(func.count())
            .select_from(CorporateAction)
            .where(
                CorporateAction.symbol.in_(family(flag.symbol, chains)),
                CorporateAction.action_type.in_(MOVES_PRICE),
                CorporateAction.ex_date >= flag.date - before,
                CorporateAction.ex_date <= flag.date + after,
            )
        )
        if known:
            flag.status, flag.checked_at = STATUS_FOUND, fetched_at
        else:
            unexplained.append(flag)
    return unexplained


def lookup_flagged_symbols(
    session: Session, source: SymbolActionSource, today: date
) -> dict[str, int]:
    """Ask NSE (by symbol) about every due flag, store the actions, and mark each flag.

    A stock is asked once even with several flags. A failed ask leaves the flags ``new`` so the
    next run tries again; it never stops the run. The caller commits.
    """
    result = {"looked_up": 0, "found_action": 0, "no_action": 0, "failed": 0}
    fetched_at = datetime.now().replace(microsecond=0)
    due = due_flags(session, today)
    unexplained = mark_explained_flags(session, due, fetched_at)
    result["found_action"] += len(due) - len(unexplained)  # already explained by a stored action
    by_symbol: dict[str, list[JumpFlag]] = {}
    for flag in unexplained:
        by_symbol.setdefault(flag.symbol, []).append(flag)
    for symbol, flags in by_symbol.items():
        try:
            raw_rows = source.fetch_symbol_actions(symbol)
        except NSEDownloadError as exc:
            logger.warning(
                "Could not look up %s on NSE (%s); will try again next run.", symbol, exc
            )
            result["failed"] += 1
            for flag in flags:
                flag.check_count += 1  # a symbol that keeps failing is given up after MAX_TRIES
            continue
        rows, _ = build_action_rows(raw_rows, fetched_at)
        store_corporate_actions(session, rows)
        moving = _price_moving_dates(rows)
        result["looked_up"] += 1
        for flag in flags:
            near = any(explains_gap(ex_date, flag.date) for ex_date in moving)
            flag.status = STATUS_FOUND if near else STATUS_NONE
            flag.check_count += 1
            flag.checked_at = fetched_at
            result[flag.status] += 1
    session.flush()
    return result


def run_jump_flag_check(
    session: Session | None = None,
    source: SymbolActionSource | None = None,
    today: date | None = None,
) -> dict[str, int]:
    """Scan for new gap flags, then look the due ones up on NSE. Returns the counts.

    The first run (no flags saved yet) scans the whole stored history; later runs rescan the
    last ``JUMP_FLAG_LOOKBACK_DAYS`` days. ``session`` is used as given and not committed.
    """
    today = today or date.today()
    with use_session(session) as s:
        first_run = s.scalar(select(func.count()).select_from(JumpFlag)) == 0
        start = None if first_run else today - timedelta(days=settings.JUMP_FLAG_LOOKBACK_DAYS)
        flags = scan_for_flags(s, start, today)
        new_flags = save_flags(s, flags)
        # Re-judge flags not yet explained against what is stored now: new actions (or a changed
        # match window) may explain old gaps without another NSE call.
        not_found = list(s.scalars(select(JumpFlag).where(JumpFlag.status != STATUS_FOUND)))
        mark_explained_flags(s, not_found, datetime.now().replace(microsecond=0))
        result = lookup_flagged_symbols(s, source or NSEReportsDownloader(), today)
    return {"flagged": len(flags), "new_flags": new_flags, **result}
