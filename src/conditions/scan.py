"""
Scan the indicator cache with a condition, one batch of whole stocks at a time
==============================================================================
``scan(condition, on_day=day)`` gives the stocks where the condition is true on ``day`` (the
screener); ``on_day=None`` gives every true stock-day (sparse signals for a backtest).

Why batches: every part of a condition looks back inside one stock only (see ``evaluate.py``),
so evaluating ~100 whole stocks at a time gives exactly the answer of one table holding every
stock, while memory stays at one batch (a few MB) instead of the whole cache (about 500 MB in
pandas). Any indicator with any numbers works; nothing is precomputed or written.

A one-day scan also skips the history it cannot use: it reads only each stock's newest rows up
to the day, as many as the condition's longest look-back needs (``history.rows_needed``), which
is about half the cache for the usual swing conditions. A part repeated in a condition is
computed once per batch.

``explain(condition, history)`` says, for one stock's last row, which top-level parts are true
and the numbers on each side, for the "why it matched" panel.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pandas as pd

from config import settings
from src.computation import cache_reader
from src.conditions.describe import describe, top_level_parts, uses_index
from src.conditions.evaluate import evaluate, evaluate_number
from src.conditions.history import rows_needed
from src.conditions.nodes import CompareNode, Node


@dataclass
class ScanResult:
    """The matching rows plus how much was scanned (shown on the page)."""

    rows: pd.DataFrame
    stocks_scanned: int = 0
    seconds: float = 0.0
    day: date | None = None
    value_columns: list[str] = field(default_factory=list)


def scan(
    condition: Node,
    *,
    on_day: date | None = None,
    values: Mapping[str, Node] | None = None,
    benchmarks: pd.DataFrame | None = None,
) -> ScanResult:
    """Rows where ``condition`` is true, read and evaluated one batch of whole stocks at a time.

    ``on_day``: keep only that day (None keeps every true stock-day). ``values``: extra number
    parts to show next to each match, as ``{"column name": part}``; they are computed on the
    same batch, so they cost no extra read. Empty rows when the cache is missing.
    """
    started = time.perf_counter()
    values = dict(values or {})
    if benchmarks is None and (
        uses_index(condition) or any(uses_index(part) for part in values.values())
    ):
        benchmarks = cache_reader.read_benchmarks()
    saved = set(cache_reader.saved_columns())
    columns = [name for name in settings.CACHE_BASE_COLUMNS if name in saved]
    # A one-day scan reads only the recent rows its longest look-back needs (history.py).
    last_rows = None if on_day is None else rows_needed_for([condition, *values.values()])

    hits: list[pd.DataFrame] = []
    stocks = 0
    batches = cache_reader.iter_stock_batches(columns=columns, until=on_day, last_rows=last_rows)
    for batch in batches:
        stocks += batch["symbol"].nunique()
        memo: dict[str, pd.Series] = {}  # parts shared by the condition and the value columns
        mask = evaluate(condition, batch, benchmarks, memo)
        if on_day is not None:
            mask &= batch["date"] == on_day
        if not mask.any():
            continue
        found = batch.loc[mask].copy()
        for name, part in values.items():
            found[name] = evaluate_number(part, batch, benchmarks, memo)[mask].to_numpy()
        hits.append(found)

    rows = pd.concat(hits, ignore_index=True) if hits else pd.DataFrame(columns=columns)
    if "symbol" in rows.columns:
        rows["symbol"] = rows["symbol"].astype("str")  # batches hold plain objects for speed
    return ScanResult(
        rows=rows,
        stocks_scanned=stocks,
        seconds=time.perf_counter() - started,
        day=on_day,
        value_columns=list(values),
    )


def rows_needed_for(parts: list[Node]) -> int | None:
    """The most recent rows per stock that every part needs (None = the whole history)."""
    counts = [rows_needed(part) for part in parts]
    return None if any(count is None for count in counts) else max(counts, default=1)


def value_parts(condition: Node, limit: int = 8) -> dict[str, Node]:
    """The numbers a condition compares, named by their text (constants and plain fields left
    out): the scanner shows them as columns so a user sees why each stock matched."""
    parts: dict[str, Node] = {}
    for part in top_level_parts(condition):
        if not isinstance(part, CompareNode):
            continue
        for side in (part.left, part.right):
            if side.type in ("number", "field"):
                continue
            parts.setdefault(describe(side), side)
            if len(parts) >= limit:
                return parts
    return parts


def explain(
    condition: Node, history: pd.DataFrame, benchmarks: pd.DataFrame | None = None
) -> list[dict[str, Any]]:
    """For the LAST row of one stock's ``history``: each top-level part, true or not, and the
    numbers on both sides of a compare (None when unknown)."""
    if history.empty:
        return []
    if benchmarks is None and uses_index(condition):
        benchmarks = cache_reader.read_benchmarks()
    history = history.sort_values(["symbol", "date"], kind="stable").reset_index(drop=True)
    lines = []
    for part in top_level_parts(condition):
        passed = bool(evaluate(part, history, benchmarks).iloc[-1])
        line: dict[str, Any] = {"text": describe(part), "passed": passed}
        if isinstance(part, CompareNode):
            line["left"] = _last(evaluate_number(part.left, history, benchmarks))
            line["right"] = _last(evaluate_number(part.right, history, benchmarks))
        lines.append(line)
    return lines


def _last(series: pd.Series) -> float | None:
    value = series.iloc[-1]
    return None if pd.isna(value) else float(value)
