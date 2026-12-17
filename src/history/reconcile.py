"""Compare our match history with the owner's Chartink exports.

Chartink and this engine should agree on which stocks a scan matched on a day. They differ for
known reasons (Chartink does not always adjust a split, bonus or consolidation: ROADMAP risk 6), so
each difference is marked when the stock had a corporate action in the 60 days before. The owner
judges the result; nothing here is a pass/fail gate. Exports are read from a path the user passes
(a folder of ``YYYY-MM-DD.csv`` files, or one CSV with a ``date`` column); they are never copied
into the repository.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import pyarrow.compute as pc
import pyarrow.parquet as pq
from sqlalchemy import select
from sqlalchemy.orm import Session

from config import settings
from src.common.db import use_session
from src.db.models import AdjFactor

ACTION_WINDOW_DAYS = 60


@dataclass(frozen=True)
class ChartinkFiles:
    matches: pd.DataFrame  # ``date``, ``symbol``
    dates: list[date]  # every day Chartink answered, including a day with no match


@dataclass(frozen=True)
class Reconciliation:
    per_date: pd.DataFrame  # date, ours, theirs, both, only_ours, only_theirs, compared
    only_ours: pd.DataFrame  # date, symbol, recent_action
    only_theirs: pd.DataFrame  # date, symbol, recent_action
    unknown_symbols: pd.DataFrame  # date, symbol: Chartink stocks with no row in our cache
    unexplained: int  # differences without a corporate action nearby (or without action data)


def _csv_files(path: Path) -> list[Path]:
    if not path.exists():
        raise FileNotFoundError(f"no Chartink export at {path}")
    return sorted(path.glob("*.csv")) if path.is_dir() else [path]


def _column(frame: pd.DataFrame, wanted: str) -> str | None:
    return next((c for c in frame.columns if c.strip().lower() == wanted), None)


def read_chartink(path: Path) -> ChartinkFiles:
    """Read an export: a folder of ``YYYY-MM-DD.csv`` files, or one CSV with ``date``, ``Symbol``.

    The symbol column may be named ``Symbol`` or ``symbol``; symbols are trimmed and upper-cased.
    A ``date`` column must hold ISO dates (YYYY-MM-DD, a time part is allowed); anything else is an
    error, because a day-first date would silently become another day.
    A file named by its day counts as a day Chartink answered even when it has no rows.
    """
    frames: list[pd.DataFrame] = []
    dates: set[date] = set()
    for file in _csv_files(path):
        raw = pd.read_csv(file, dtype=str).rename(columns=lambda c: c.strip())
        symbol_column = _column(raw, "symbol")
        if symbol_column is None:
            raise ValueError(f"{file.name}: no Symbol column; columns found: {list(raw.columns)}")
        symbols = raw[symbol_column].dropna().str.strip().str.upper()
        symbols = symbols[symbols != ""]
        date_column = _column(raw, "date")
        if date_column is not None:
            cells = raw.loc[symbols.index, date_column]
            # ISO only: "05-12-2026" would be read as 12 May, a wrong day with no warning
            parsed = pd.to_datetime(cells, format="ISO8601", errors="coerce")
            if parsed.isna().any():
                bad = cells[parsed.isna()].iloc[0]
                raise ValueError(f"{file.name}: dates must be YYYY-MM-DD; got {bad!r}")
            days = parsed.dt.date
        else:
            try:
                day = date.fromisoformat(file.stem)
            except ValueError as error:
                raise ValueError(
                    f"{file.name}: no date column, and the file name is not YYYY-MM-DD"
                ) from error
            days = pd.Series(day, index=symbols.index)
            dates.add(day)
        dates.update(days)
        frames.append(pd.DataFrame({"date": days, "symbol": symbols}))
    matches = (
        pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=["date", "symbol"])
    )
    matches = matches.drop_duplicates().sort_values(["date", "symbol"]).reset_index(drop=True)
    return ChartinkFiles(matches=matches, dates=sorted(dates))


def load_action_dates(session: Session | None = None) -> pd.DataFrame:
    """The ex-dates of split, bonus and similar adjustments (``symbol``, ``date``)."""
    with use_session(session) as s:
        rows = s.execute(select(AdjFactor.symbol, AdjFactor.date)).all()
    return pd.DataFrame(rows, columns=["symbol", "date"])


def cache_symbols() -> set[str]:
    """Every symbol in the indicator cache (empty when there is none)."""
    path = settings.INDICATORS_CACHE_PATH
    if not path.exists():
        return set()
    column = pq.read_table(path, columns=["symbol"])["symbol"]
    return set(pc.unique(column).to_pylist())


def _recent_action(rows: pd.DataFrame, actions: pd.DataFrame | None) -> pd.Series:
    """True when the stock had an action in the 60 days up to the day (NA: no action data)."""
    if actions is None:
        return pd.Series(pd.NA, index=rows.index, dtype="boolean")
    by_symbol = {
        symbol: [pd.Timestamp(d).date() for d in group["date"]]
        for symbol, group in actions.groupby("symbol")
    }
    window = timedelta(days=ACTION_WINDOW_DAYS)
    flags = [
        any(day - window < ex <= day for ex in by_symbol.get(symbol, ()))
        for day, symbol in zip(rows["date"], rows["symbol"], strict=True)
    ]
    return pd.Series(flags, index=rows.index, dtype="boolean")


def compare(
    ours: pd.DataFrame,
    chartink: ChartinkFiles,
    *,
    known_symbols: set[str] | None = None,
    actions: pd.DataFrame | None = None,
) -> Reconciliation:
    """Per day: what both found, and what only we or only Chartink found.

    Only days Chartink answered are compared; a day we have and Chartink has no file for is shown
    with ``compared`` False and is not a miss. A Chartink stock with no row in our cache
    (``known_symbols``) is listed as unknown, not as something we missed.
    """
    theirs = chartink.matches
    if known_symbols is not None:
        is_known = theirs["symbol"].isin(known_symbols)
        unknown = theirs[~is_known].reset_index(drop=True)
        theirs = theirs[is_known]
    else:
        unknown = pd.DataFrame(columns=["date", "symbol"])
    answered = set(chartink.dates)
    ours_pairs = set(zip(ours["date"], ours["symbol"], strict=True))
    their_pairs = set(zip(theirs["date"], theirs["symbol"], strict=True))

    def _diff(pairs: set, other: set, compared_only: bool) -> pd.DataFrame:
        rows = sorted(p for p in pairs - other if not compared_only or p[0] in answered)
        frame = pd.DataFrame(rows, columns=["date", "symbol"])
        frame["recent_action"] = _recent_action(frame, actions)
        return frame

    only_ours = _diff(ours_pairs, their_pairs, compared_only=True)
    only_theirs = _diff(their_pairs, ours_pairs, compared_only=False)

    all_days = sorted({d for d, _ in ours_pairs} | answered | {d for d, _ in their_pairs})
    their_total = chartink.matches.groupby("date").size()
    records = []
    for day in all_days:
        compared = day in answered
        ours_day = {s for d, s in ours_pairs if d == day}
        theirs_day = {s for d, s in their_pairs if d == day}
        records.append(
            {
                "date": day,
                "ours": len(ours_day),
                "theirs": int(their_total.get(day, 0)),
                "both": len(ours_day & theirs_day),
                "only_ours": len(ours_day - theirs_day) if compared else 0,
                "only_theirs": len(theirs_day - ours_day),
                "compared": compared,
            }
        )
    per_date = pd.DataFrame(records)
    differences = pd.concat([only_ours, only_theirs], ignore_index=True)
    explained = differences["recent_action"].fillna(False).astype(bool)  # no data: not explained
    unexplained = int((~explained).sum())
    return Reconciliation(
        per_date=per_date,
        only_ours=only_ours,
        only_theirs=only_theirs,
        unknown_symbols=unknown,
        unexplained=unexplained,
    )
