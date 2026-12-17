"""Run one scan for the API: one at a time, with a time limit and a small result memory.

Memory (1 GB server): a scan streams the cache in batches and keeps only the matches. Only the
finished answer (plain rows) is remembered, never a ``ScanResult`` or its DataFrames. A second
scan that arrives while one runs is refused (``ScanBusyError``) instead of waiting, so two scans
never run together. A repeated condition on an unchanged cache is answered from memory without
taking the lock.
"""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from collections.abc import Sequence
from typing import Any

from api import deps
from config import settings
from src.common.numbers import finite_number
from src.common.scan_limit import scan_time_limit
from src.conditions import Node, active_condition, parse_condition
from src.conditions.key import condition_key
from src.conditions.scan import ScanResult, ScanTimeLimitError, scan, value_parts
from src.history.matches import history_grid, history_matches

logger = logging.getLogger(__name__)

__all__ = ["ScanBusyError", "ScanTimeLimitError", "reset_scan_cache", "run_history", "run_scan"]

BUSY_MESSAGE = "Another scan is running. Try again in a few seconds."

# One scan at a time: two scans at once would double the memory.
_SCAN_LOCK = threading.Lock()
# Finished answers, newest last: {(condition key, cache token): answer} for a scan and
# {("history", condition key, days, series, cache token): answer} for a history.
_RESULTS: OrderedDict[tuple[Any, ...], dict[str, Any]] = OrderedDict()
_RESULTS_LOCK = threading.Lock()  # guards the dict only (never held during a scan)

# The % change column is computed under a private name, so it cannot clash with a value column.
_CHANGE_1D_NAME = "\0change_1d"
_CHANGE_1D_PART = parse_condition(
    {"type": "indicator", "name": "percent_change", "params": {"length": 1}}
)


class ScanBusyError(Exception):
    """Another scan is running; the API answers 429."""


def reset_scan_cache() -> None:
    """Forget every remembered scan (used by the tests)."""
    with _RESULTS_LOCK:
        _RESULTS.clear()


def _remembered(key: tuple[Any, ...]) -> dict[str, Any] | None:
    with _RESULTS_LOCK:
        answer = _RESULTS.get(key)
        if answer is not None:
            _RESULTS.move_to_end(key)
        return answer


def _remember(key: tuple[Any, ...], answer: dict[str, Any]) -> None:
    with _RESULTS_LOCK:
        _RESULTS[key] = answer
        _RESULTS.move_to_end(key)
        while len(_RESULTS) > max(1, settings.SCAN_CACHE_ENTRIES):
            _RESULTS.popitem(last=False)


def _build_answer(result: ScanResult, day: Any) -> dict[str, Any]:
    """Turn a ``ScanResult`` into plain JSON-safe data; the DataFrame is dropped afterwards."""
    columns = [name for name in result.value_columns if name != _CHANGE_1D_NAME]
    frame = result.rows
    rows: list[dict[str, Any]] = []
    for record in frame.to_dict("records") if not frame.empty else []:
        market_cap = finite_number(record.get("market_cap"))
        rows.append(
            {
                "symbol": str(record["symbol"]),
                "series": str(record["series"]),
                "close": finite_number(record.get("close")),
                "change_1d": finite_number(record.get(_CHANGE_1D_NAME)),
                "market_cap_crore": (
                    None if market_cap is None else market_cap / settings.RUPEES_PER_CRORE
                ),
                "values": {name: finite_number(record.get(name)) for name in columns},
            }
        )
    return {
        "day": str(day),
        "stocks_scanned": int(result.stocks_scanned),
        "series_stocks": {str(k): int(v) for k, v in result.series_stocks.items()},
        "seconds": float(result.seconds),
        "value_columns": columns,
        "rows": rows,
        "part_counts": {
            path: {str(s): int(n) for s, n in counts.items()}
            for path, counts in result.part_counts.items()
        },
    }


def run_scan(condition: Node) -> dict[str, Any]:
    """Scan the newest day with ``condition`` and return the answer as plain data.

    Raises ``ConditionError`` (bad or fully switched-off tree), ``NoDataError`` (no cache),
    ``ScanBusyError`` (another scan is running) and ``ScanTimeLimitError`` (stopped; never
    remembered).
    """
    active = active_condition(condition)  # raises ConditionError early, before any lock
    day = deps.cache_reader.latest_day()
    if day is None:
        raise deps.NoDataError
    key = (condition_key(condition), deps.cache_token())
    answer = _remembered(key)
    if answer is not None:
        return answer
    if not _SCAN_LOCK.acquire(blocking=False):
        raise ScanBusyError(BUSY_MESSAGE)
    try:
        answer = _remembered(key)  # a scan that just finished may have stored it
        if answer is not None:
            return answer
        values = dict(value_parts(active, limit=settings.SCAN_VALUE_COLUMNS_MAX))
        values[_CHANGE_1D_NAME] = _CHANGE_1D_PART
        result = scan(
            condition,
            on_day=day,
            values=values,
            time_limit_seconds=scan_time_limit(),
            with_counts=True,
        )
        answer = _build_answer(result, day)
        del result  # only the plain rows stay in memory
        _remember(key, answer)
    finally:
        _SCAN_LOCK.release()
    logger.info(
        "Scan: %d matches of %d stocks in %.1f s",
        len(answer["rows"]),
        answer["stocks_scanned"],
        answer["seconds"],
    )
    return answer


def run_history(condition: Node, days: int, series: Sequence[str] | None = None) -> dict[str, Any]:
    """The stock-by-day grid of ``condition`` over the last ``days`` trading days, as plain data.

    One at a time with scans (the same lock), the same time limit, and the same small answer
    memory; nothing is written to disk. Raises like ``run_scan``.
    """
    active_condition(condition)  # raises ConditionError early, before any lock
    if deps.cache_reader.latest_day() is None:
        raise deps.NoDataError
    key = (
        "history",
        condition_key(condition),
        days,
        tuple(sorted(series or ())),
        deps.cache_token(),
    )
    answer = _remembered(key)
    if answer is not None:
        return answer
    if not _SCAN_LOCK.acquire(blocking=False):
        raise ScanBusyError(BUSY_MESSAGE)
    try:
        answer = _remembered(key)  # a run that just finished may have stored it
        if answer is not None:
            return answer
        matches, dates, result = history_matches(
            condition,
            days=days,
            series=series,
            time_limit_seconds=scan_time_limit(),
            maximum=settings.API_HISTORY_GRID_DAYS_MAX,
        )
        answer = {
            **history_grid(matches, dates, max_rows=settings.API_HISTORY_GRID_ROWS_MAX),
            "data_date": dates[-1].isoformat(),
            "stocks_scanned": int(result.stocks_scanned),
            "seconds": float(result.seconds),
        }
        del matches, result  # only the plain grid stays in memory
        _remember(key, answer)
    finally:
        _SCAN_LOCK.release()
    logger.info(
        "History: %d stocks over %d days in %.1f s",
        answer["total_stocks"],
        len(answer["days"]),
        answer["seconds"],
    )
    return answer
