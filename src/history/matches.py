"""Match history: which stocks a condition matched on each of the last N trading days.

One ``scan(condition)`` pass over the cache gives every matching stock-day of the last ``days``
trading dates (each batch of whole stocks is evaluated once, with no look-ahead; only ``symbol``
and ``date`` of a match are kept, so the result stays small). The
result is saved as ``<condition id>.parquet`` (``date``, ``symbol``) next to a run record. Only the
command line writes these files, never the API (decision 19).
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

import pandas as pd
import pyarrow.compute as pc
import pyarrow.parquet as pq

from config import settings
from src.conditions.nodes import Node
from src.conditions.scan import scan
from src.history.runs import RunRecord, condition_id, make_run, write_run


@dataclass(frozen=True)
class HistoryResult:
    condition: Node
    matches: pd.DataFrame  # ``date``, ``symbol``: sorted by date, then symbol
    dates: list[date]  # the trading dates covered (a date with no match is still listed)
    run: RunRecord


def trading_dates() -> list[date]:
    """Every trading date in the indicator cache, oldest first ([] when there is no cache)."""
    path = settings.INDICATORS_CACHE_PATH
    if not path.exists():
        return []
    column = pq.read_table(path, columns=["date"])["date"]
    unique = pd.to_datetime(pc.unique(column).to_pandas()).sort_values()
    return [stamp.date() for stamp in unique]


def compute_history(
    condition: Node, *, days: int, time_limit_seconds: float | None = None
) -> HistoryResult:
    """The matches of ``condition`` on each of the last ``days`` trading dates of the cache."""
    maximum = settings.HISTORY_MAX_DAYS
    if not 1 <= days <= maximum:
        raise ValueError(f"days must be between 1 and {maximum}, got {days}")
    dates = trading_dates()
    if not dates:
        raise ValueError("no indicator cache to scan: run python run_pipeline.py --refresh-cache")
    wanted = dates[-days:]
    result = scan(
        condition,
        time_limit_seconds=time_limit_seconds,
        since=wanted[0],
        keep=["symbol", "date"],
    )
    rows = result.rows
    if rows.empty:
        matches = pd.DataFrame({"date": pd.Series([], dtype=object), "symbol": []})
    else:
        matches = rows.loc[rows["date"].isin(wanted), ["date", "symbol"]]
    matches = matches.sort_values(["date", "symbol"]).reset_index(drop=True)
    run = make_run(condition, replace(result, rows=matches), data_date=wanted[-1], days=days)
    return HistoryResult(condition=condition, matches=matches, dates=wanted, run=run)


def _path(cid: str) -> Path:
    return settings.HISTORY_DIR / f"{cid}.parquet"


def save_history(history: HistoryResult) -> Path:
    """Write the matches (temp file, then rename) and the run record; returns the matches file."""
    path = _path(condition_id(history.condition))
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".tmp")
    history.matches.to_parquet(tmp_path, index=False, engine="pyarrow")
    tmp_path.replace(path)
    write_run(history.run)
    return path


def read_history(cid: str) -> pd.DataFrame:
    """The saved matches of condition ``cid`` (``date``, ``symbol``), dates as plain dates."""
    path = _path(cid)
    if not path.exists():
        raise FileNotFoundError(f"no match history {cid!r} in {path.parent}")
    matches = pd.read_parquet(path)
    matches["date"] = pd.to_datetime(matches["date"]).dt.date
    return matches[["date", "symbol"]]
