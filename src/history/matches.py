"""Match history: which stocks a condition matched on each of the last N trading days.

One ``scan(condition)`` pass over the cache gives every matching stock-day of the last ``days``
trading dates (each batch of whole stocks is evaluated once, with no look-ahead; only ``symbol``
and ``date`` of a match are kept, so the result stays small). The
result is saved as ``<condition id>.parquet`` (``date``, ``symbol``) next to a run record. Only the
command line writes these files, never the API (decision 19).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date
from pathlib import Path

import pandas as pd
import pyarrow.compute as pc
import pyarrow.parquet as pq

from config import settings
from src.conditions.nodes import Node
from src.conditions.scan import ScanResult, scan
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


def history_matches(
    condition: Node,
    *,
    days: int,
    series: Sequence[str] | None = None,
    time_limit_seconds: float | None = None,
    maximum: int | None = None,
) -> tuple[pd.DataFrame, list[date], ScanResult]:
    """The matches of ``condition`` on each of the last ``days`` trading dates, with no run record.

    One ``scan()`` pass (``since`` and ``keep`` keep it small). ``matches`` has ``date``,
    ``symbol`` and ``series``, sorted by date then symbol, limited to ``series`` when given.
    Returns the matches, the trading dates covered (a date with no match is still listed) and the
    raw ``ScanResult`` (for its counts). No git call and no file: the API uses this one too.
    """
    limit = settings.HISTORY_MAX_DAYS if maximum is None else maximum
    if not 1 <= days <= limit:
        raise ValueError(f"days must be between 1 and {limit}, got {days}")
    dates = trading_dates()
    if not dates:
        raise ValueError("no indicator cache to scan: run python run_pipeline.py --refresh-cache")
    wanted = dates[-days:]
    result = scan(
        condition,
        time_limit_seconds=time_limit_seconds,
        since=wanted[0],
        keep=["symbol", "date", "series"],
    )
    rows = result.rows
    if rows.empty:
        matches = pd.DataFrame({"date": pd.Series([], dtype=object), "symbol": [], "series": []})
    else:
        keep = rows["date"].isin(wanted)
        if series is not None:
            keep &= rows["series"].isin(list(series))
        matches = rows.loc[keep, ["date", "symbol", "series"]]
    matches = matches.sort_values(["date", "symbol"]).reset_index(drop=True)
    return matches, wanted, result


def history_grid(matches: pd.DataFrame, dates: list[date], *, max_rows: int) -> dict:
    """The stock-by-day grid as plain data: day headers, true counts per day, capped rows.

    A row is a stock that matched on at least one day; ``days_hit`` holds indexes into ``days``.
    Rows go by days hit (most first), then symbol. ``counts`` count every match, also of the
    stocks cut by ``max_rows``.
    """
    index = {day: number for number, day in enumerate(dates)}
    counts = [0] * len(dates)
    hits: dict[tuple[str, str], list[int]] = {}
    for day, symbol, series in matches[["date", "symbol", "series"]].itertuples(index=False):
        number = index[day]
        counts[number] += 1
        hits.setdefault((str(symbol), str(series)), []).append(number)
    ordered = sorted(hits.items(), key=lambda item: (-len(item[1]), item[0][0]))
    rows = [
        {"symbol": symbol, "series": series, "days_hit": sorted(numbers)}
        for (symbol, series), numbers in ordered[:max_rows]
    ]
    return {
        "days": [day.isoformat() for day in dates],
        "counts": counts,
        "rows": rows,
        "total_stocks": len(ordered),
        "truncated": len(ordered) > max_rows,
    }


def compute_history(
    condition: Node, *, days: int, time_limit_seconds: float | None = None
) -> HistoryResult:
    """The matches of ``condition`` on each of the last ``days`` trading dates of the cache."""
    matches, wanted, result = history_matches(
        condition, days=days, time_limit_seconds=time_limit_seconds
    )
    matches = matches[["date", "symbol"]]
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
