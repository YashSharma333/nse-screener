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

A scan can be given a time limit (the scanner page passes ``settings.SCAN_TIME_LIMIT_SECONDS``).
The clock is checked between batches, with no threads or signals: once the limit has passed, the
scan stops before the next batch and raises ``ScanTimeLimitError`` instead of returning a partial
answer. Without a limit (the default: the CLI and scans over every day) it always finishes.

``explain(condition, history)`` says, for one stock's last row, which top-level parts are true
and the numbers on each side, for the "why it matched" panel.
"""

from __future__ import annotations

import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pandas as pd

from config import settings
from src.computation import cache_reader
from src.computation.rs_rating import attach_rs_rating, prepare_rs_rating
from src.conditions.active import active_condition, is_on
from src.conditions.describe import (
    describe,
    describe_line,
    top_level_parts,
    uses_index,
    uses_rs_rating,
)
from src.conditions.evaluate import RS_RATING_NOT_BUILT, evaluate, evaluate_number
from src.conditions.history import rows_needed
from src.conditions.nodes import CompareNode, ConditionError, Node
from src.conditions.paths import active_parts, true_false_paths


@dataclass
class ScanResult:
    """The matching rows plus how much was scanned (shown on the page)."""

    rows: pd.DataFrame
    stocks_scanned: int = 0
    seconds: float = 0.0
    day: date | None = None
    value_columns: list[str] = field(default_factory=list)
    # Filled only by ``scan(..., with_counts=True)`` on a one-day scan; {} otherwise.
    part_counts: dict[str, dict[str, int]] = field(default_factory=dict)
    series_stocks: dict[str, int] = field(default_factory=dict)


class ScanTimeLimitError(Exception):
    """A scan ran past its time limit and was stopped between two batches (no partial answer)."""

    def __init__(self, limit_seconds: float, seconds: float, stocks_scanned: int) -> None:
        self.limit_seconds = limit_seconds
        self.seconds = seconds
        self.stocks_scanned = stocks_scanned
        super().__init__(
            f"This scan was stopped after {seconds:.0f} s (the time limit is "
            f"{limit_seconds:g} s) with {stocks_scanned:,} stocks checked, so it has no result. "
            "Simplify the condition (fewer parts, or shorter look-backs than EMA 200) "
            "and run it again."
        )


def scan(
    condition: Node,
    *,
    on_day: date | None = None,
    values: Mapping[str, Node] | None = None,
    benchmarks: pd.DataFrame | None = None,
    time_limit_seconds: float | None = None,
    with_counts: bool = False,
    since: date | None = None,
    keep: Sequence[str] | None = None,
) -> ScanResult:
    """Rows where ``condition`` is true, read and evaluated one batch of whole stocks at a time.

    ``on_day``: keep only that day (None keeps every true stock-day). ``values``: extra number
    parts to show next to each match, as ``{"column name": part}``; they are computed on the
    same batch, so they cost no extra read. Empty rows when the cache is missing.
    ``time_limit_seconds``: stop with ``ScanTimeLimitError`` when a new batch would start after
    this many seconds (None: no limit). A scan whose last batch ends late still returns.
    ``since``: keep only matches on that day or later (the rows before it are still read, because
    look-backs need them). ``keep``: the columns of each match to return (plus the value columns);
    None keeps every column. Both keep a scan over many days small.
    ``with_counts`` (needs ``on_day``): also fill ``ScanResult.series_stocks`` (the stocks of each
    series with a row on ``on_day``) and ``ScanResult.part_counts`` (per path of ``paths.py``,
    the stocks of each series passing that part on its own, with its off children dropped; parts
    that are off, below an off group or left empty are absent). The counts are added up inside
    the same pass and share the batch's ``memo``, so they cost no extra read and only small
    integer dicts stay in memory.
    """
    started = time.perf_counter()
    # Switched-off parts are pruned once here, so they are not read (rows_needed) either;
    # evaluate and evaluate_number prune again, which costs nothing when there is nothing to prune.
    values = {name: active_condition(part) for name, part in (values or {}).items()}
    active = active_condition(condition)
    inputs = scan_inputs([active, *values.values()], benchmarks)
    benchmarks, rs = inputs.benchmarks, inputs.rs
    saved = set(cache_reader.saved_columns())
    columns = [name for name in settings.CACHE_BASE_COLUMNS if name in saved]
    # A one-day scan reads only the recent rows its longest look-back needs (history.py).
    last_rows = None if on_day is None else rows_needed_for([active, *values.values()])

    counting = with_counts and on_day is not None
    counted = _counted_parts(condition) if counting else {}
    series_stocks: dict[str, int] = {}
    part_counts: dict[str, dict[str, int]] = {path: {} for path in counted}
    hits: list[pd.DataFrame] = []
    stocks = 0
    batches = cache_reader.iter_stock_batches(columns=columns, until=on_day, last_rows=last_rows)
    for batch in batches:
        # The clock is checked before each batch after the first, so a scan that has read its
        # last batch is never stopped.
        elapsed = time.perf_counter() - started
        if time_limit_seconds is not None and stocks and elapsed > time_limit_seconds:
            raise ScanTimeLimitError(time_limit_seconds, elapsed, stocks)
        if rs is not None:
            batch = attach_rs_rating(batch, rs)  # a copy; the condition reads its rs_rating column
        stocks += batch["symbol"].nunique()
        memo: dict[str, pd.Series] = {}  # parts shared by the condition and the value columns
        mask = evaluate(active, batch, benchmarks, memo)
        if counting:
            day_rows = batch.loc[batch["date"] == on_day]
            _add(series_stocks, day_rows.groupby("series")["symbol"].nunique())
            for path, part in counted.items():
                # The root is the scan's own mask. The other parts are evaluated on the whole
                # batch and masked to the day afterwards (not cut to the day first): their
                # look-backs need the earlier rows, and this is the same evaluate as the scan.
                passed = mask if path == "" else evaluate(part, batch, benchmarks, memo)
                per_series = passed[day_rows.index].groupby(day_rows["series"]).sum()
                _add(part_counts[path], per_series)
        if on_day is not None:
            mask &= batch["date"] == on_day
        if since is not None:
            mask &= batch["date"] >= since  # earlier rows are still READ (look-backs need them)
        if not mask.any():
            continue
        found = batch.loc[mask].copy()
        for name, part in values.items():
            found[name] = evaluate_number(part, batch, benchmarks, memo)[mask].to_numpy()
        if keep is not None:
            found = found[[*keep, *values]]  # the caller needs less: keeps a long scan small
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
        series_stocks=series_stocks,
        part_counts=part_counts,
    )


@dataclass(frozen=True)
class ScanInputs:
    """What a run over many batches reads once: the index closes and the RS Rating lookup."""

    benchmarks: pd.DataFrame | None
    rs: pd.Series | None  # from ``prepare_rs_rating``; attach it to each batch


def scan_inputs(parts: Sequence[Node], benchmarks: pd.DataFrame | None = None) -> ScanInputs:
    """The files the (already pruned) ``parts`` need, read once for the whole run.

    Shared by ``scan`` and the backtester, so both read an index or RS Rating part the same
    way. Raises ``ConditionError`` when a part reads RS Rating and the file is not built.
    """
    if benchmarks is None and any(uses_index(part) for part in parts):
        benchmarks = cache_reader.read_benchmarks()
    rs = None
    if any(uses_rs_rating(part) for part in parts):
        rs_table = cache_reader.read_rs_rating()
        if rs_table.empty:
            raise ConditionError(RS_RATING_NOT_BUILT)
        rs = prepare_rs_rating(rs_table)  # once per run, not once per batch
    return ScanInputs(benchmarks=benchmarks, rs=rs)


def _counted_parts(condition: Node) -> dict[str, Node]:
    """The parts to count, as ``{path: part without its off children}``.

    Left out: switched-off parts, everything below a switched-off group, and a part that cannot
    be pruned (every child off), so counting never crashes the scan.
    """
    counted: dict[str, Node] = {}
    off_paths: list[str] = []
    for path, part in true_false_paths(condition):
        below_off = any(path.startswith(f"{off}.") for off in off_paths)
        if not is_on(part) or below_off:
            off_paths.append(path)
            continue
        try:
            counted[path] = active_condition(part)
        except ConditionError:
            off_paths.append(path)  # nothing left of this part, so nothing below it counts
    return counted


def _add(total: dict[str, int], per_series: pd.Series) -> None:
    """Add one batch's per-series counts to the running totals."""
    for series, number in per_series.items():
        total[str(series)] = total.get(str(series), 0) + int(number)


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


def _with_rs_rating(condition: Node, history: pd.DataFrame) -> pd.DataFrame:
    """``history`` with the ``rs_rating`` column when the condition reads it."""
    if not uses_rs_rating(condition):
        return history
    if history.empty:
        return history
    rs = cache_reader.read_rs_rating(symbols=history["symbol"].unique().tolist())
    if rs.empty and not settings.RS_RATING_CACHE_PATH.exists():
        raise ConditionError(RS_RATING_NOT_BUILT)  # a stock with no ratings is just "not passed"
    return attach_rs_rating(history, rs)


def explain(
    condition: Node, history: pd.DataFrame, benchmarks: pd.DataFrame | None = None
) -> list[dict[str, Any]]:
    """For the LAST row of one stock's ``history``: each top-level part, true or not, and the
    numbers on both sides of a compare (None when unknown)."""
    if history.empty:
        return []
    if benchmarks is None and uses_index(condition):
        benchmarks = cache_reader.read_benchmarks()
    history = _with_rs_rating(condition, history)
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


def explain_tree(
    condition: Node, history: pd.DataFrame, benchmarks: pd.DataFrame | None = None
) -> list[dict[str, Any]]:
    """For the LAST row of one stock's ``history``: one line per true/false part (see
    ``true_false_paths``), switched-off parts included, in the same order.

    A line is ``{path, text, on, passed, left, right}``. ``on`` is True when the part and all
    its parents are switched on and (for a group) something is left after pruning. ``passed``
    judges the part on its own (its parents are not applied) and is None when it is off or
    there is no history. ``left``/``right`` are the compare's two sides (None for groups, off
    parts, and a side that has no value).
    """
    if benchmarks is None and uses_index(condition):
        benchmarks = cache_reader.read_benchmarks()
    if not history.empty:
        history = _with_rs_rating(condition, history)
        history = history.sort_values(["symbol", "date"], kind="stable").reset_index(drop=True)
    lines = []
    for path, part, active in active_parts(condition):
        line: dict[str, Any] = {
            "path": path,
            "text": describe_line(part),
            "on": active is not None,
            "passed": None,
            "left": None,
            "right": None,
        }
        if active is not None and not history.empty:
            line["passed"] = bool(evaluate(active, history, benchmarks).iloc[-1])
            if isinstance(active, CompareNode):
                line["left"] = _last(evaluate_number(active.left, history, benchmarks))
                line["right"] = _last(evaluate_number(active.right, history, benchmarks))
        lines.append(line)
    return lines


def _last(series: pd.Series) -> float | None:
    value = series.iloc[-1]
    return None if pd.isna(value) else float(value)
