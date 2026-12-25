"""Stage A of a backtest: every entry signal, walked forward to its exit, one stock at a time.

The price file is streamed a batch of whole stocks at a time (never ten years of every stock at
once). For each stock the entry condition and the exit rules are evaluated, and every signal
inside the period is handed to ``walk_trade``, which uses only that stock's own bars. A trade's
end never depends on the portfolio, so the portfolio stage (sizing, position limits, cash) can
later pick among these candidates without changing how any one of them ends.

The result is the list of CANDIDATE trades, not the trades taken: several signals of one stock
may overlap, and more may arrive on a day than there are free slots.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from config import settings
from src.backtest.prices import iter_price_batches
from src.backtest.simulate import Bars, Walk, walk_trade
from src.computation.rs_rating import attach_rs_rating
from src.conditions import active_condition, evaluate, evaluate_number, parse_condition
from src.conditions.describe import uses_rs_rating
from src.conditions.scan import scan_inputs
from src.strategies.spec import StrategySpec

logger = logging.getLogger(__name__)

# The Wilder ATR the stop and the trailing stop read (the same part the signals command uses).
ATR_PART = parse_condition({"type": "indicator", "name": "atr", "params": {"length": 14}})

COLUMNS = [
    "symbol",
    "series",
    "signal_date",
    "entry_date",
    "entry_price",
    "initial_stop",
    "target",
    "exit_date",
    "exit_price",
    "exit_reason",
    "r_multiple",
    "signal_turnover",
    "partial_exit_date",
    "partial_exit_price",
    "partial_exit_reason",
]


@dataclass(frozen=True)
class Candidates:
    """The candidate trades (``COLUMNS``, sorted for the portfolio stage) and what was skipped."""

    rows: pd.DataFrame
    signals: int  # entry signals inside the period and series, including the skipped ones
    skipped: dict[str, int]  # signals that gave no trade: ``no_fill`` and ``bad_stop``


def _needs_atr(spec: StrategySpec) -> bool:
    exit_spec = spec.exit
    return exit_spec.stop_loss_type in ("atr", "trailing_atr") or (
        exit_spec.trailing_stop_type == "atr"
    )


def _stock_slices(symbols: np.ndarray) -> list[tuple[int, int]]:
    """(start, end) of each stock's rows in a batch sorted by symbol."""
    if len(symbols) == 0:
        return []
    changes = np.flatnonzero(symbols[1:] != symbols[:-1]) + 1
    starts = np.concatenate(([0], changes))
    ends = np.concatenate((changes, [len(symbols)]))
    return list(zip(starts.tolist(), ends.tolist(), strict=True))


def find_candidates(
    spec: StrategySpec,
    *,
    start: date,
    end: date,
    series: tuple[str, ...] | None = None,
) -> Candidates:
    """Every entry signal of ``spec`` from ``start`` to ``end``, walked to its exit.

    ``series`` limits the stocks (None: every series). Rows before ``start`` are still read
    (look-backs need them); rows after ``end`` are never read, so a trade still open at ``end``
    exits at the last close up to it (``end_of_data``). Raises ``ValueError`` when the entry
    condition matches on more than ``BACKTEST_MAX_SIGNALS`` stock-days, ``ConditionError`` for a
    bad condition or an RS Rating rule without the RS file, and
    ``BacktestPricesMissingError`` without the price file.
    """
    entry = active_condition(spec.entry.condition)
    rules = [active_condition(rule) for rule in spec.exit.exit_rules]
    stop_expr = (
        active_condition(spec.exit.stop_loss_expr)
        if spec.exit.stop_loss_type == "expression" and spec.exit.stop_loss_expr is not None
        else None
    )
    parts = [entry, *rules, ATR_PART]
    if stop_expr is not None:
        parts.append(stop_expr)
    inputs = scan_inputs(parts)
    if (
        uses_rs_rating(entry)
        or any(uses_rs_rating(rule) for rule in rules)
        or (stop_expr is not None and uses_rs_rating(stop_expr))
    ):
        logger.warning(
            "RS Rating exists only for the days of the indicator cache (about two years): "
            "earlier days have no rating, so a rule on it cannot be true there"
        )
    wanted = None if series is None else set(series)
    needs_atr = _needs_atr(spec)
    rows: list[tuple] = []
    signals = 0
    skipped = {"no_fill": 0, "bad_stop": 0}

    for batch in iter_price_batches(until=end):
        if inputs.rs is not None:
            batch = attach_rs_rating(batch, inputs.rs)
        memo: dict[str, pd.Series] = {}
        count = len(batch)
        signal = evaluate(entry, batch, inputs.benchmarks, memo).to_numpy(dtype=bool)
        flags = None
        if rules:
            flags = np.zeros(count, dtype=bool)
            for rule in rules:
                flags |= evaluate(rule, batch, inputs.benchmarks, memo).to_numpy(dtype=bool)
        atr = (
            evaluate_number(ATR_PART, batch, inputs.benchmarks, memo).to_numpy(dtype=float)
            if needs_atr
            else np.full(count, np.nan)
        )
        stop_prices = (
            evaluate_number(stop_expr, batch, inputs.benchmarks, memo).to_numpy(dtype=float)
            if stop_expr is not None
            else None
        )
        dates = batch["date"].to_numpy()
        symbols = batch["symbol"].to_numpy()
        kinds = batch["series"].to_numpy()
        open_ = batch["open"].to_numpy(dtype=float)
        high = batch["high"].to_numpy(dtype=float)
        low = batch["low"].to_numpy(dtype=float)
        close = batch["close"].to_numpy(dtype=float)
        volume = batch["volume"].to_numpy(dtype=float)
        for first, last in _stock_slices(symbols):
            hits = np.flatnonzero(signal[first:last])
            hits = [
                int(i)
                for i in hits
                if start <= dates[first + i] <= end
                and (wanted is None or kinds[first + i] in wanted)
            ]
            if not hits:
                continue
            signals += len(hits)
            if signals > settings.BACKTEST_MAX_SIGNALS:
                raise ValueError(
                    f"this condition matches too often ({signals:,} signals so far; the limit "
                    f"is {settings.BACKTEST_MAX_SIGNALS:,}): narrow it, or shorten the period"
                )
            bars = Bars(
                dates=dates[first:last],
                open=open_[first:last],
                high=high[first:last],
                low=low[first:last],
                close=close[first:last],
                volume=volume[first:last],
                atr=atr[first:last],
            )
            stock_flags = None if flags is None else flags[first:last]
            stock_stop_prices = None if stop_prices is None else stop_prices[first:last]
            for index in hits:
                walk = walk_trade(bars, index, spec.exit, stock_flags, stock_stop_prices)
                if not isinstance(walk, Walk):
                    skipped[walk] += 1
                    continue
                rows.append(
                    (
                        str(symbols[first]),
                        str(kinds[first + index]),
                        dates[first + index],
                        dates[first + walk.entry_index],
                        walk.entry_price,
                        walk.initial_stop,
                        np.nan if walk.target is None else walk.target,
                        dates[first + walk.exit_index],
                        walk.exit_price,
                        walk.reason,
                        walk.r_multiple,
                        close[first + index] * volume[first + index],
                        None if walk.partial is None else dates[first + walk.partial.index],
                        np.nan if walk.partial is None else walk.partial.price,
                        None if walk.partial is None else walk.partial.reason,
                    )
                )
    table = pd.DataFrame(rows, columns=COLUMNS)
    table = table.sort_values(
        ["entry_date", "signal_turnover", "symbol"], ascending=[True, False, True], kind="stable"
    ).reset_index(drop=True)
    return Candidates(rows=table, signals=signals, skipped=skipped)
