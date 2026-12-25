"""One trade walked forward bar by bar under the locked backtest rules (decision 16).

A trade only ever looks at its own stock's bars, and at each bar only at what was known then, so
the portfolio stage can pick which trades to take without changing how any one of them ends.

The rules, in the order they are applied:

* The signal is at the close of day ``s``; the fill is the OPEN of day ``s + 1`` (no fill when
  there is no such day or it has no volume).
* The initial stop, the target and R use that raw open. Slippage and fees are added by the cost
  functions later, not here.
* Each bar from the entry bar on: an open at or below the stop exits at the open (a gap); else a
  low at or below the stop exits at the stop; else an open at or above the target exits at the
  open; else a high at or above the target exits at the target. A bar that reaches both stop and
  target is therefore a stop.
* At the close of each bar the trailing stop and the break-even move are updated from the highs
  up to and including that bar; they apply from the next bar. A stop never loosens.
* Time exits and exit rules are signals at a close, so they fill at the next open. The entry day
  is session 1 of ``max_holding_days``.
* A position still open on a stock's last bar exits at that close (``end_of_data``).
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from src.strategies.risk import initial_stop, r_multiple, target_price, trail_next
from src.strategies.spec import ExitSpec

# The two bar-by-bar stops and the target that need a price level the engine does not have.
_UNSUPPORTED = {"stop_loss_type": "support", "target_type": "resistance"}
_ATR_STOPS = ("atr", "trailing_atr")


@dataclass(frozen=True)
class Bars:
    """One stock's daily bars, oldest first. ``atr`` is the Wilder 14-day value at each close."""

    dates: np.ndarray
    open: np.ndarray
    high: np.ndarray
    low: np.ndarray
    close: np.ndarray
    volume: np.ndarray
    atr: np.ndarray

    def __post_init__(self) -> None:
        sizes = {len(a) for a in (self.dates, self.open, self.high, self.low, self.close)}
        sizes |= {len(self.volume), len(self.atr)}
        if len(sizes) != 1:
            raise ValueError("every column of Bars must have the same length")


@dataclass(frozen=True)
class PartialFill:
    """One partial exit fill taken before the final exit."""

    index: int
    price: float
    reason: str  # partial_target or gap_partial_target


@dataclass(frozen=True)
class Walk:
    """How one trade ended.

    ``reason``: stop, gap_stop, target, gap_target, time, rule or end_of_data.
    """

    entry_index: int
    entry_price: float
    initial_stop: float
    target: float | None
    exit_index: int
    exit_price: float
    reason: str
    r_multiple: float
    partial: PartialFill | None = None


def _check_supported(exit_spec: ExitSpec) -> None:
    for field, kind in _UNSUPPORTED.items():
        if getattr(exit_spec, field) == kind:
            raise ValueError(
                f"{field} '{kind}' is not supported in a backtest: it needs a price level "
                "the engine does not have"
            )


def _finite(value: float) -> bool:
    return math.isfinite(value)


def walk_trade(
    bars: Bars,
    signal_index: int,
    exit_spec: ExitSpec,
    exit_flags: np.ndarray | None = None,
    stop_prices: np.ndarray | None = None,
) -> Walk | str:
    """Walk the trade signalled at the close of ``signal_index``.

    Returns the ``Walk``, or a skip reason: ``"no_fill"`` (no next day, no volume or no usable
    open) or ``"bad_stop"`` (the stop cannot be placed, for example an unknown ATR or a dynamic
    stop at/above the entry open).
    ``exit_flags[i]`` true means an exit rule is true at the close of bar ``i``.
    ``stop_prices[signal_index]`` provides the precomputed initial stop price when
    ``exit_spec.stop_loss_type == "expression"``.
    Raises ``ValueError`` for a stop or target type the engine does not support.
    """
    _check_supported(exit_spec)
    n = len(bars.close)
    entry = signal_index + 1
    if entry >= n:
        return "no_fill"
    entry_price = float(bars.open[entry])
    volume = float(bars.volume[entry])
    if not _finite(entry_price) or entry_price <= 0 or not _finite(volume) or volume <= 0:
        return "no_fill"

    signal_atr = float(bars.atr[signal_index])
    try:
        if exit_spec.stop_loss_type == "expression":
            if stop_prices is None:
                return "bad_stop"
            raw_stop = float(stop_prices[signal_index])
            if not _finite(raw_stop) or raw_stop <= 0:
                return "bad_stop"
            stop = round(raw_stop, 2)
        else:
            if exit_spec.stop_loss_type in _ATR_STOPS and not _finite(signal_atr):
                return "bad_stop"
            if exit_spec.stop_loss_value is None:
                return "bad_stop"
            stop = initial_stop(
                entry_price,
                exit_spec.stop_loss_type,
                exit_spec.stop_loss_value,
                atr=signal_atr if _finite(signal_atr) else None,
            )
        if stop <= 0 or stop >= entry_price:
            return "bad_stop"
        target = target_price(entry_price, stop, exit_spec.target_type, exit_spec.target_value)
    except ValueError:
        return "bad_stop"
    first_stop = stop
    risk = entry_price - first_stop
    breakeven_at = (
        None
        if exit_spec.move_to_breakeven_at_r is None
        else entry_price + exit_spec.move_to_breakeven_at_r * risk
    )
    partial_spec = exit_spec.partial_exit
    partial_price = (
        None
        if partial_spec is None
        else target_price(
            entry_price, first_stop, partial_spec.trigger_type, partial_spec.trigger_value
        )
    )
    partial: PartialFill | None = None

    def done(index: int, price: float, reason: str) -> Walk:
        if partial is None or partial_spec is None:
            final_r = r_multiple(price, entry_price, first_stop)
        else:
            frac = partial_spec.exit_fraction
            final_r = round(
                frac * r_multiple(partial.price, entry_price, first_stop)
                + (1.0 - frac) * r_multiple(price, entry_price, first_stop),
                2,
            )
        return Walk(
            entry_index=entry,
            entry_price=entry_price,
            initial_stop=first_stop,
            target=target,
            exit_index=index,
            exit_price=price,
            reason=reason,
            r_multiple=final_r,
            partial=partial,
        )

    highest = -math.inf
    for i in range(entry, n):
        open_, high, low = float(bars.open[i]), float(bars.high[i]), float(bars.low[i])
        # 1. the bar itself: stop first, then optional partial exit, then full target
        if open_ <= stop:
            return done(i, open_, "gap_stop")
        if low <= stop:
            return done(i, stop, "stop")
        if partial is None and partial_price is not None:
            if open_ >= partial_price:
                partial = PartialFill(i, open_, "gap_partial_target")
            elif high >= partial_price:
                partial = PartialFill(i, partial_price, "partial_target")
        if target is not None:
            if open_ >= target:
                return done(i, open_, "gap_target")
            if high >= target:
                return done(i, target, "target")
        # 2. the close: update the stop for the next bar from the highs up to this bar
        highest = max(highest, high)
        if breakeven_at is not None and highest >= breakeven_at:
            stop = max(stop, entry_price)
        if (
            partial is not None
            and partial_spec is not None
            and partial_spec.move_sl_to_breakeven_after_partial
        ):
            stop = max(stop, entry_price)
        bar_atr = float(bars.atr[i])
        if exit_spec.trailing_stop_type != "none" and exit_spec.trailing_stop_value is not None:
            stop = trail_next(
                stop,
                highest,
                exit_spec.trailing_stop_type,
                exit_spec.trailing_stop_value,
                atr=bar_atr if _finite(bar_atr) else None,
            )
        # 3. exits decided at this close fill at the next open
        if i == n - 1:
            return done(i, float(bars.close[i]), "end_of_data")
        if exit_flags is not None and bool(exit_flags[i]):
            return done(i + 1, float(bars.open[i + 1]), "rule")
        if exit_spec.max_holding_days is not None and i - entry + 1 >= exit_spec.max_holding_days:
            return done(i + 1, float(bars.open[i + 1]), "time")
    raise AssertionError("unreachable: the last bar always returns")  # pragma: no cover
