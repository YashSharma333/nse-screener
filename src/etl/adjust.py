"""Corporate Actions Adjustment Engine
===================================
Turns NSE's official corporate actions (splits, bonuses, consolidations, rights issues) into
the events that adjust prices, and keeps them in the small ``adj_factors`` table. Adjusted
prices are not stored: ``src.etl.adjusted_prices`` computes them from raw prices and these events.

One simple method (task CA2):

1. Read the official exact factors from the ``corporate_actions`` table
   (``get_price_adjustment_events``; fill the table with ``--download-corporate-actions``).
2. Keep only events that fall inside the stock's price history (``build_events``).
3. Apply the owner's corrections from ``config/adjustment_overrides.csv`` (final word).
4. ``refresh_adjustment_events`` stores them; ``adjusted_prices`` multiplies the older prices.

Prices are never used to GUESS a ratio. A big overnight price move that no applied event
explains is only written to a review report (``find_unexplained_jumps``), never applied.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from config import settings
from config.settings import (
    ADJUSTMENT_OVERRIDES_FILE,
    JUMP_REPORT_MAX_BAD_DAY_SHARE,
    JUMP_REPORT_MIN_RATIO,
    JUMP_REPORT_MIN_SYMBOLS,
)
from src.common.db import use_session
from src.common.symbols import normalise_symbol
from src.db.models import AdjFactor, CorporateAction, DailyPrice
from src.db.upsert import upsert_rows
from src.etl.continuity import MAX_DAYS_TO_EX_DAY, write_continuity_report
from src.ingestion.corporate_actions_store import get_price_adjustment_events
from src.ingestion.renames import RenameChains, family, load_chains_from_db

logger = logging.getLogger("src.etl.adjust")

# Columns of the applied-events table (one row per symbol and ex-date).
EVENT_COLUMNS = ["symbol", "date", "factor", "source", "kinds"]
# Columns of the review report (big price moves that no applied event explains).
JUMP_COLUMNS = ["symbol", "date", "ratio", "implied_factor", "close_prev", "close", "reason"]
# Columns of the gap report (all large overnight price dislocations).
GAP_COLUMNS = [
    "symbol",
    "date",
    "move_type",
    "pct_change",
    "close_prev",
    "close",
    "ratio",
    "has_corp_action",
    "action_type",
]


class CorporateActionsMissingError(RuntimeError):
    """The ``corporate_actions`` table is empty, so there is nothing official to adjust with."""


def _has_preceding_trading_day(
    work: pd.DataFrame,
    global_trading_days: Sequence[date] | None,
    non_trading_days: set[date] | None,
) -> np.ndarray:
    """Return True for rows whose previous stored row is the market's previous trading day.

    Why: a price change across a data gap may hide several days of normal moves, so such
    rows must not be used to detect a corporate action. ``work`` needs the columns
    ``date`` and ``date_prev`` (datetimes).
    """
    cur_dates = work["date"].dt.date.to_numpy()
    prev_dates = work["date_prev"].dt.date.to_numpy()

    holidays = non_trading_days or set()

    if global_trading_days is not None and len(global_trading_days) > 1:
        sorted_g_days = sorted(set(global_trading_days))
        prev_g_map = {sorted_g_days[i]: sorted_g_days[i - 1] for i in range(1, len(sorted_g_days))}

        consecutive = np.array(
            [prev_dates[i] == prev_g_map.get(cur_dates[i]) for i in range(len(cur_dates))],
            dtype=bool,
        )
    else:
        consecutive = np.zeros(len(cur_dates), dtype=bool)
        for i in range(len(cur_dates)):
            d_prev = prev_dates[i]
            d_curr = cur_dates[i]
            bus_count = int(np.busday_count(d_prev, d_curr))
            if bus_count <= 1:
                consecutive[i] = True
            elif holidays:
                days_between = pd.date_range(
                    d_prev + pd.Timedelta(days=1), d_curr - pd.Timedelta(days=1)
                )
                intermediate_weekdays = [d.date() for d in days_between if d.weekday() < 5]
                if all(d in holidays for d in intermediate_weekdays):
                    consecutive[i] = True
    return consecutive


OVERRIDE_ACTIONS = ("apply", "ignore")


def load_adjustment_overrides(path: Path | None = None) -> pd.DataFrame:
    """Read the owner-approved corrections from a CSV file (default: settings path).

    Columns: ``symbol, date, action, factor, reason``.
    - ``apply``: use exactly this ``factor`` for the event on that date (for example
      0.5 for a 1:1 bonus). Use it to approve an unclear jump from the review report.
    - ``ignore``: cancel an event the detector applied by mistake.

    A missing file means "no overrides". A bad row raises ``ValueError`` that names the
    file and the row, so a typo can never silently change adjusted prices.
    """
    target = path or ADJUSTMENT_OVERRIDES_FILE
    columns = ["symbol", "date", "action", "factor", "reason"]
    if not Path(target).exists():
        return pd.DataFrame(columns=columns)

    raw = pd.read_csv(target, dtype=str, keep_default_na=False)
    missing = [col for col in columns if col not in raw.columns]
    if missing:
        raise ValueError(f"adjustment_overrides {target}: missing columns {missing}")

    records = []
    for position, row in raw.iterrows():
        label = f"adjustment_overrides {target} row {position + 2}"
        action = row["action"].strip().lower()
        if action not in OVERRIDE_ACTIONS:
            raise ValueError(f"{label}: action must be one of {OVERRIDE_ACTIONS}, got '{action}'")
        try:
            event_date = date.fromisoformat(row["date"].strip())
        except ValueError as exc:
            raise ValueError(f"{label}: bad date '{row['date']}' (use YYYY-MM-DD)") from exc
        factor = np.nan
        if action == "apply":
            try:
                factor = float(row["factor"])
            except ValueError as exc:
                raise ValueError(f"{label}: 'apply' needs a numeric factor") from exc
            if not factor > 0:
                raise ValueError(f"{label}: factor must be above 0, got {factor}")
        records.append(
            {
                "symbol": normalise_symbol(row["symbol"]),
                "date": event_date,
                "action": action,
                "factor": factor,
                "reason": row["reason"].strip(),
            }
        )
    return pd.DataFrame(records, columns=columns)


def read_official_events(
    session: Session | None = None, symbols: Sequence[str] | None = None
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Read the official exact events and the actions that need review from the database.

    Why it stops on an empty table: with no official data every price would silently be
    "not adjusted" and the old adjustment would be wiped. A clear error is safer.
    """
    with use_session(session) as s:
        stored = s.execute(select(func.count()).select_from(CorporateAction)).scalar() or 0
        if stored == 0:
            raise CorporateActionsMissingError(
                "The corporate_actions table is empty. "
                "Run: python run_pipeline.py --download-corporate-actions"
            )
        return get_price_adjustment_events(s, symbols=symbols)


def _keep_events_inside_price_history(
    official: pd.DataFrame, df: pd.DataFrame, chains: RenameChains | None = None
) -> pd.DataFrame:
    """Keep official events whose ex-date lies inside the symbol's stored price history.

    Why: the official table also holds FUTURE ex-dates (the downloader looks ahead) and
    actions from before a stock was listed here. ``cumulative_factors`` would apply a future
    event to every stored price, which is wrong until the ex-date has actually happened.
    An event needs prices before it (to adjust) and a price on or after it (it happened).

    With ``chains`` the history is that of the whole renamed stock (all its names). Why: an
    event can fall in the gap between two names (the old one stopped on 28 Feb, the new one
    started on 7 Mar, ex-date 3 Mar), inside no single name's history but inside the stock's.
    Such an event is kept once, under the stock's current name.
    """
    if official.empty:
        return official
    stored_dates = pd.DataFrame({"symbol": df["symbol"], "day": pd.to_datetime(df["date"]).dt.date})
    span = stored_dates.groupby("symbol")["day"].agg(first="min", last="max")
    first = official["symbol"].map(span["first"])
    last = official["symbol"].map(span["last"])
    stored = first.notna()  # symbols with no stored prices at all are skipped
    own_inside = pd.Series(False, index=official.index)
    own_inside[stored] = (official.loc[stored, "date"] > first[stored]) & (
        official.loc[stored, "date"] <= last[stored]
    )
    inside = own_inside.copy()
    if chains is not None and stored.any():
        stock_first, stock_last = _stock_spans(span, official.loc[stored, "symbol"], chains)
        inside[stored] |= (official.loc[stored, "date"] > stock_first) & (
            official.loc[stored, "date"] <= stock_last
        )
    skipped = len(official) - int(inside.sum())
    if skipped:
        logger.info(
            "Skipped %d official events outside the stored price history "
            "(future ex-dates, before listing, or symbol not stored).",
            skipped,
        )
    kept = official[inside]
    if chains is None:
        return kept
    return _one_event_per_stock(kept, own_inside[inside], chains)


def _stock_spans(
    span: pd.DataFrame, symbols: pd.Series, chains: RenameChains
) -> tuple[pd.Series, pd.Series]:
    """For each symbol (aligned to its index), the first and last stored day of the whole stock."""
    firsts: dict[str, Any] = {}
    lasts: dict[str, Any] = {}
    for symbol in symbols.unique():
        names = [name for name in family(symbol, chains) if name in span.index]
        firsts[symbol] = min(span.loc[name, "first"] for name in names)
        lasts[symbol] = max(span.loc[name, "last"] for name in names)
    return symbols.map(firsts), symbols.map(lasts)


def _one_event_per_stock(
    events: pd.DataFrame, has_prices_that_day: pd.Series, chains: RenameChains
) -> pd.DataFrame:
    """Keep every event whose own name has prices on its ex-date (as before), and add each
    event found only through the whole stock's history once, under the stock's current name.

    Why not de-duplicate everything: two companies the rename table wrongly ties together (DTIL
    and DVL) can both have a real event on the same day; an event that is inside its own name's
    history is never dropped. The downloader files an action under every name of a renamed
    stock, so the extra copies of an event that is already kept are left out.
    """
    own = has_prices_that_day.reindex(events.index)
    kept, rest = events[own], events[~own]
    if rest.empty:
        return kept
    current = rest["symbol"].map(chains.get_current)
    seen = set(zip(kept["symbol"].map(chains.get_current), kept["date"], strict=True))
    new = rest.assign(_stock=current, _is_current=rest["symbol"] == current)
    new = new[[(s, d) not in seen for s, d in zip(new["_stock"], new["date"], strict=True)]]
    new = new.sort_values(["_stock", "date", "_is_current"], ascending=[True, True, False])
    new = new.drop_duplicates(["_stock", "date"], keep="first")
    return pd.concat([kept, new.drop(columns=["_stock", "_is_current"])]).sort_index()


def _apply_overrides(
    events: pd.DataFrame, overrides: pd.DataFrame, df: pd.DataFrame
) -> pd.DataFrame:
    """Apply the owner's ``apply`` and ``ignore`` rows on top of the official events.

    An override replaces the official event of the same symbol and date (``apply`` puts the
    owner's factor in its place, ``ignore`` just removes it). If the owner's factor differs
    from the official one it is logged, so a stale override never hides in the CSV.
    """
    if overrides.empty:
        return events

    # Only look at the symbols named in the overrides: the full table has millions of rows.
    subset = df[df["symbol"].isin(overrides["symbol"])]
    price_days = {
        (row.symbol, pd.Timestamp(row.date).date())
        for row in subset[["symbol", "date"]].itertuples()
    }
    official_factor = {(row.symbol, row.date): float(row.factor) for row in events.itertuples()}

    handled = set()
    new_rows = []
    for ov in overrides.to_dict("records"):
        key = (ov["symbol"], ov["date"])
        if key not in price_days:
            logger.warning("Override for %s on %s ignored: no price row for that date.", *key)
            continue
        handled.add(key)
        known = official_factor.get(key)
        if ov["action"] == "apply":
            if known is not None and np.isclose(known, ov["factor"], rtol=1e-6):
                # Why warn: the row adds nothing today, but if NSE later moves the ex-date the
                # override would still apply on the old date and the stock is adjusted twice.
                logger.warning(
                    "Override for %s on %s is redundant: NSE's official factor is the same. "
                    "Remove the row from the overrides file.",
                    *key,
                )
            elif known is not None:
                logger.warning(
                    "Override for %s on %s uses factor %s but the official factor is %s.",
                    *key,
                    ov["factor"],
                    known,
                )
            new_rows.append(
                {
                    "symbol": ov["symbol"],
                    "date": ov["date"],
                    "factor": ov["factor"],
                    "source": "override",
                    "kinds": "",
                }
            )

    if not events.empty:
        taken = pd.Series(
            list(zip(events["symbol"], events["date"], strict=True)), index=events.index
        )
        events = events[~taken.isin(handled)]
    if new_rows:
        events = pd.concat([events, pd.DataFrame(new_rows, columns=EVENT_COLUMNS)])
    return events.sort_values(["symbol", "date"]).reset_index(drop=True)


def build_events(
    official: pd.DataFrame,
    df: pd.DataFrame,
    overrides: pd.DataFrame | None = None,
    chains: RenameChains | None = None,
) -> pd.DataFrame:
    """Build the events that adjust prices: official factors, then the owner's overrides.

    ``official`` comes from ``read_official_events``; ``df`` holds the stored prices
    (``symbol`` and ``date`` columns). Returns one row per symbol and ex-date with
    ``EVENT_COLUMNS``. ``factor`` is what older prices are multiplied by. ``chains`` (the rename
    chains) makes an event count when it is inside the history of the renamed stock.
    """
    events = _keep_events_inside_price_history(official, df, chains)
    events = events.assign(source="official")
    events = events.reindex(columns=EVENT_COLUMNS)
    events["factor"] = events["factor"].astype(float)
    if overrides is not None:
        events = _apply_overrides(events, overrides, df)
    return events.sort_values(["symbol", "date"]).reset_index(drop=True)


def find_jumps(
    df: pd.DataFrame,
    global_trading_days: Sequence[date] | None = None,
    non_trading_days: set[date] | None = None,
) -> pd.DataFrame:
    """Every overnight move of ``JUMP_REPORT_MIN_RATIO`` or more, in either direction.

    ``df`` needs ``symbol``, ``date`` and ``close``. A move is ``previous close / close``,
    compared with the previous stored row of the same symbol. Rows after a data gap are
    left out (the move may hide several normal days). Returns ``symbol, day, close_prev,
    close, ratio``; ``ratio`` is ``close_prev / close`` (above 1 = price fell).

    Why one function: the review report and the gap report use the same candidates and
    only differ in what they add (explained-by-event check or move type).
    """
    columns = ["symbol", "day", "close_prev", "close", "ratio"]
    if df.empty or "close" not in df.columns:
        return pd.DataFrame(columns=columns)

    work = df[["symbol", "date", "close"]].copy()
    work["date"] = pd.to_datetime(work["date"])
    work = work.sort_values(["symbol", "date"]).reset_index(drop=True)
    work["close_prev"] = work.groupby("symbol")["close"].shift(1)  # shift inside each symbol
    work["date_prev"] = work.groupby("symbol")["date"].shift(1)

    usable = (work["close_prev"] > 0) & (work["close"] > 0)
    ratio = work["close_prev"] / work["close"].where(work["close"] > 0)
    size = np.maximum(ratio, 1.0 / ratio)
    candidates = work[usable & (size >= JUMP_REPORT_MIN_RATIO)].copy()
    candidates["ratio"] = ratio[candidates.index]
    if candidates.empty:
        return pd.DataFrame(columns=columns)

    consecutive = _has_preceding_trading_day(candidates, global_trading_days, non_trading_days)
    candidates = candidates[consecutive].copy()
    candidates["day"] = candidates["date"].dt.date
    return candidates[columns].reset_index(drop=True)


def _review_types(official_review: pd.DataFrame | None) -> dict[tuple[str, date], list[str]]:
    """Map (symbol, date) to the NSE action types that need a person's review."""
    types: dict[tuple[str, date], list[str]] = {}
    if official_review is not None and not official_review.empty:
        for row in official_review.itertuples():
            types.setdefault((row.symbol, row.date), []).append(row.action_type)
    return types


def _drop_market_wide_jump_days(jumps: pd.DataFrame, total_symbols: int) -> pd.DataFrame:
    """Cross-sectional guard: many symbols jumping on one date means bad data, not actions."""
    if total_symbols < JUMP_REPORT_MIN_SYMBOLS or jumps.empty:
        return jumps
    per_day = jumps.groupby("day")["symbol"].nunique()
    bad_days = per_day[per_day / total_symbols > JUMP_REPORT_MAX_BAD_DAY_SHARE].index.tolist()
    for bad_day in bad_days:
        logger.warning(
            "Cross-sectional guard: %d / %d symbols jumped on %s. "
            "Treating as a data problem and leaving this date out of the review report.",
            per_day[bad_day],
            total_symbols,
            bad_day,
        )
    return jumps[~jumps["day"].isin(bad_days)]


def find_unexplained_jumps(
    df: pd.DataFrame,
    events: pd.DataFrame,
    official_review: pd.DataFrame | None = None,
    global_trading_days: Sequence[date] | None = None,
    non_trading_days: set[date] | None = None,
    total_db_symbols: int | None = None,
) -> pd.DataFrame:
    """List big overnight price moves that no applied event explains. Report only.

    Why report it: a split or bonus missing from NSE's list (or a wrong ex-date) shows up
    here, and the owner can approve it in ``config/adjustment_overrides.csv``. Nothing in
    this report changes a price.

    ``reason`` is ``official action needs review: <type>`` when NSE lists a rights issue,
    demerger or similar on that date, otherwise ``no official action``. Rows after a data
    gap and market-wide jumps (bad data) are skipped.
    """
    jumps = find_jumps(df, global_trading_days, non_trading_days)
    if jumps.empty:
        return pd.DataFrame(columns=JUMP_COLUMNS)

    total_symbols = total_db_symbols if total_db_symbols is not None else df["symbol"].nunique()
    jumps = _drop_market_wide_jump_days(jumps, total_symbols)

    explained = (
        set(zip(events["symbol"], events["date"], strict=True)) if not events.empty else set()
    )
    review_types = _review_types(official_review)

    rows = []
    for jump in jumps.itertuples():
        key = (jump.symbol, jump.day)
        if key in explained:
            continue
        types = review_types.get(key)
        reason = (
            f"official action needs review: {', '.join(sorted(set(types)))}"
            if types
            else "no official action"
        )
        rows.append(
            {
                "symbol": jump.symbol,
                "date": jump.day,
                "ratio": round(float(jump.ratio), 4),
                "implied_factor": round(1.0 / float(jump.ratio), 4),
                "close_prev": float(jump.close_prev),
                "close": float(jump.close),
                "reason": reason,
            }
        )
    return pd.DataFrame(rows, columns=JUMP_COLUMNS)


def find_big_gaps(
    df: pd.DataFrame,
    events: pd.DataFrame | None = None,
    official_review: pd.DataFrame | None = None,
    global_trading_days: Sequence[date] | None = None,
    non_trading_days: set[date] | None = None,
) -> pd.DataFrame:
    """Classify every big overnight gap-up and gap-down (a move of 1.25x or more).

    GAP_DOWN: the price fell; GAP_UP: it rose. Each row says whether an official corporate
    action or review item sits on that date. Report only.
    """
    jumps = find_jumps(df, global_trading_days, non_trading_days)
    if jumps.empty:
        return pd.DataFrame(columns=GAP_COLUMNS)

    explained: dict[tuple[str, date], str] = {}
    if events is not None and not events.empty:
        for event in events.itertuples():
            explained[(event.symbol, event.date)] = str(getattr(event, "kinds", "corporate_action"))
    review_types = _review_types(official_review)

    jumps = jumps.assign(
        pct_change=((jumps["close"] - jumps["close_prev"]) / jumps["close_prev"] * 100).round(2),
        gap_ratio=(jumps["close_prev"] / jumps["close"]).round(4),
    )
    rows = []
    for jump in jumps.itertuples():
        key = (jump.symbol, jump.day)
        action_parts = []
        if key in explained:
            action_parts.append(explained[key])
        action_parts.extend(review_types.get(key, []))
        rows.append(
            {
                "symbol": jump.symbol,
                "date": jump.day,
                "move_type": "GAP_DOWN" if jump.close < jump.close_prev else "GAP_UP",
                "pct_change": float(jump.pct_change),
                "close_prev": float(jump.close_prev),
                "close": float(jump.close),
                "ratio": float(jump.gap_ratio),
                "has_corp_action": key in explained or key in review_types,
                "action_type": ", ".join(sorted(set(action_parts))) if action_parts else "NONE",
            }
        )
    gaps = pd.DataFrame(rows, columns=GAP_COLUMNS)
    return gaps.sort_values(["date", "symbol"]).reset_index(drop=True)


# Columns of the demerger proposal report (suggested factors, never applied by themselves).
DEMERGER_COLUMNS = [
    "symbol",
    "date",
    "ex_day",
    "prior_close",
    "ex_open",
    "suggested_factor",
    "subject",
]


def propose_demerger_factors(prices: pd.DataFrame, official_review: pd.DataFrame) -> pd.DataFrame:
    """Suggest a price factor for every demerger NSE lists. Report only, nothing is applied.

    NSE gives no ratio for a demerger, but on the ex-day it runs a special pre-open session
    that discovers the price of the remaining company. So the suggestion is
    ``ex-day open / last close before the ex-day``: the share of value the parent kept.
    The owner checks it and, if it looks right, copies it into
    ``config/adjustment_overrides.csv`` as an ``apply`` row. Why not automatic: the open also
    contains that day's news, so a person must look at it.

    ``prices`` needs ``symbol, date, open, close`` (raw); ``official_review`` is the review list
    from ``read_official_events``. Only demergers whose open fell below the last close are listed.
    """
    if official_review is None or official_review.empty or prices.empty:
        return pd.DataFrame(columns=DEMERGER_COLUMNS)
    demergers = official_review[official_review["action_type"] == "DEMERGER"]
    demergers = demergers.drop_duplicates(["symbol", "date"])
    if demergers.empty:
        return pd.DataFrame(columns=DEMERGER_COLUMNS)

    frame = prices[["symbol", "date", "open", "close"]].copy()
    frame["date"] = pd.to_datetime(frame["date"])
    frame = frame.sort_values(["symbol", "date"]).reset_index(drop=True)
    frame["prior_close"] = frame.groupby("symbol")["close"].shift(1)  # shift inside each symbol

    wanted = demergers[["symbol", "date", "subject"]].copy()
    wanted["event_date"] = pd.to_datetime(wanted["date"])
    # The ex-day is the first stored trading day on or after NSE's ex-date.
    merged = pd.merge_asof(
        wanted.sort_values("event_date"),
        frame.rename(columns={"date": "ex_day", "open": "ex_open"}).sort_values("ex_day"),
        left_on="event_date",
        right_on="ex_day",
        by="symbol",
        direction="forward",
        tolerance=pd.Timedelta(days=MAX_DAYS_TO_EX_DAY),
    ).dropna(subset=["ex_day", "prior_close", "ex_open"])
    merged = merged[(merged["prior_close"] > 0) & (merged["ex_open"] > 0)]
    merged["suggested_factor"] = (merged["ex_open"] / merged["prior_close"]).round(8)
    merged = merged[merged["suggested_factor"] < 1]
    merged["ex_day"] = merged["ex_day"].dt.date
    result = merged[DEMERGER_COLUMNS]
    return result.sort_values(["symbol", "date"]).reset_index(drop=True)


def _write_report(df: pd.DataFrame, path: Path) -> None:
    """Write one report CSV (the whole file is replaced)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)


def save_events_report(
    events_df: pd.DataFrame,
    file_path: Path | None = None,
    review_df: pd.DataFrame | None = None,
    review_path: Path | None = None,
    gaps_df: pd.DataFrame | None = None,
    gaps_path: Path | None = None,
) -> None:
    """Save applied events, unexplained jumps, and big gap moves to CSV reports for the owner."""
    target_path = file_path or (settings.REPORTS_DIR / "adj_events_review.csv")
    _write_report(events_df, target_path)
    logger.info("Saved %d applied events to %s", len(events_df), target_path)

    if review_df is not None:
        uncertain_path = review_path or (settings.REPORTS_DIR / "adj_events_uncertain.csv")
        _write_report(review_df, uncertain_path)
        logger.info(
            "Saved %d unexplained price jumps (NOT applied) to %s", len(review_df), uncertain_path
        )

    if gaps_df is not None:
        target_gaps = gaps_path or (settings.REPORTS_DIR / "adj_gaps.csv")
        _write_report(gaps_df, target_gaps)
        logger.info("Saved %d big gap moves to %s", len(gaps_df), target_gaps)


def read_prices(
    connection: Any, symbols: list[str] | None
) -> tuple[pd.DataFrame, int, list[date] | None]:
    """Read the raw prices to adjust, how many symbols the database has, and the market's days.

    Returns ``(prices, total_symbols, trading_days)``. ``total_symbols`` and ``trading_days``
    always cover the whole database (the jump reports need the full picture even when only a
    few symbols are rebuilt).
    """
    total_symbols = connection.execute(
        select(func.count(func.distinct(DailyPrice.symbol)))
    ).scalar()
    stmt = select(
        DailyPrice.symbol,
        DailyPrice.date,
        DailyPrice.open,
        DailyPrice.high,
        DailyPrice.low,
        DailyPrice.close,
        DailyPrice.prev_close,
        DailyPrice.volume,
    ).order_by(DailyPrice.symbol, DailyPrice.date)
    if symbols:
        stmt = stmt.where(DailyPrice.symbol.in_(symbols))
    prices = pd.read_sql(stmt, connection)

    days = pd.read_sql(select(DailyPrice.date).distinct().order_by(DailyPrice.date), connection)
    trading_days = pd.to_datetime(days["date"]).dt.date.tolist() if not days.empty else None
    return prices, total_symbols or 0, trading_days


def load_events(
    session: Session | None,
    prices: pd.DataFrame,
    symbols: list[str] | None,
    overrides_path: Path | None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """The events that adjust prices (official + owner overrides) and the actions to review."""
    official, official_review = read_official_events(session, symbols=symbols)
    with use_session(session) as s:
        chains = load_chains_from_db(s)
    events = build_events(
        official, prices, overrides=load_adjustment_overrides(overrides_path), chains=chains
    )
    return events, official_review


def price_span_frame(session: Session, override_symbols: Sequence[str]) -> pd.DataFrame:
    """A small ``symbol, date`` frame that is enough to build the events.

    ``build_events`` needs each symbol's first and last stored day (to keep only events inside
    the price history) and every stored day of the symbols that have an override. Reading just
    that is a few thousand rows instead of five million.
    """
    spans = session.execute(
        select(DailyPrice.symbol, func.min(DailyPrice.date), func.max(DailyPrice.date)).group_by(
            DailyPrice.symbol
        )
    ).all()
    rows = [(symbol, first) for symbol, first, _ in spans] + [(s, last) for s, _, last in spans]
    if override_symbols:
        rows += session.execute(
            select(DailyPrice.symbol, DailyPrice.date).where(
                DailyPrice.symbol.in_(list(override_symbols))
            )
        ).all()
    return pd.DataFrame(rows, columns=["symbol", "date"])


def sync_adj_factors(session: Session, events: pd.DataFrame) -> int:
    """Make ``adj_factors`` equal to ``events``, touching only what changed. Returns rows changed.

    Why only what changed: a change in this table makes the indicator cache rebuild, so an
    unchanged event must keep its row (and its ``detected_at``).
    """
    wanted = {
        (ev["symbol"], ev["date"]): round(float(ev["factor"]), 8)
        for ev in events.to_dict("records")
    }
    existing = {
        (row.symbol, row.date): round(float(row.factor), 8)
        for row in session.scalars(select(AdjFactor)).all()
    }
    gone = [key for key in existing if key not in wanted]
    new_or_changed = [key for key, value in wanted.items() if existing.get(key) != value]
    for symbol, day in gone:
        session.execute(delete(AdjFactor).where(AdjFactor.symbol == symbol, AdjFactor.date == day))
    now = datetime.now().replace(microsecond=0)
    records = [
        {
            "symbol": symbol,
            "date": day,
            "factor": wanted[(symbol, day)],
            "detected_at": now,
        }
        for symbol, day in new_or_changed
    ]
    if records:
        upsert_rows(session, AdjFactor, records, index_elements=["symbol", "date"])
    return len(gone) + len(new_or_changed)


def refresh_adjustment_events(
    session: Session | None = None, overrides_path: Path | None = None
) -> int:
    """Rebuild the events that adjust prices and store them in ``adj_factors``.

    Adjusted prices themselves are never stored: ``src.etl.adjusted_prices`` computes them from
    raw prices and these events. Official events (``corporate_actions``) plus the owner's
    overrides (``config/adjustment_overrides.csv``, the final word) make the events; events
    outside a stock's price history (future ex-dates) are skipped. Cheap: it reads each
    symbol's first and last day, not the prices. Returns how many ``adj_factors`` rows changed.
    """
    overrides = load_adjustment_overrides(overrides_path)
    with use_session(session) as s:
        official, _review = read_official_events(s)
        span = price_span_frame(s, overrides["symbol"].unique().tolist())
        events = build_events(official, span, overrides=overrides, chains=load_chains_from_db(s))
        changed = sync_adj_factors(s, events)
    logger.info("Adjustment events refreshed: %d events, %d rows changed.", len(events), changed)
    return changed


def write_adjustment_reports(
    session: Session | None = None, overrides_path: Path | None = None
) -> None:
    """Write the review reports: applied events, unexplained big jumps, big gaps and demerger
    factor proposals.

    Report only, nothing is changed. It reads every stored price, so it takes a few minutes;
    run it with ``--adjustment-reports`` when you want to look, not on every update.
    """
    with use_session(session) as s:
        prices, total_symbols, trading_days = read_prices(s.connection(), None)
        if prices.empty:
            logger.info("No prices to report on.")
            return
        events, official_review = load_events(s, prices, None, overrides_path)
        review = find_unexplained_jumps(
            prices,
            events,
            official_review,
            global_trading_days=trading_days,
            total_db_symbols=total_symbols,
        )
        gaps = find_big_gaps(prices, events, official_review, global_trading_days=trading_days)
        demergers = propose_demerger_factors(prices, official_review)
    save_events_report(events, review_df=review, gaps_df=gaps)
    demerger_path = settings.REPORTS_DIR / "adj_demerger_proposals.csv"
    _write_report(demergers, demerger_path)
    logger.info(
        "Saved %d demerger factor proposals (NOT applied) to %s", len(demergers), demerger_path
    )
    write_continuity_report(session)
