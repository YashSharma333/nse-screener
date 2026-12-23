"""
How much history a condition needs (CL-24F)
===========================================
``rows_needed(node)`` is how many of a stock's most recent rows give the same answer on the
newest of them as the stock's whole history does. A screener scan only looks at one day, so it
can read just those rows of every stock instead of all of them (about half the rows for the
usual swing conditions, so about half the time).

- Windows (SMA, WMA, Bollinger, volatility, max/min/sum/mean/count, days ago, crosses) are
  exact: SMA 50 on a day uses that day and the 49 before it, nothing older.
- Exponential averages (EMA, RSI, ATR, MACD) remember every row back to the stock's first, but
  each older row weighs less. They get enough rows that everything older together weighs less
  than ``settings.SCAN_HISTORY_TOLERANCE`` (1e-10 of the value): EMA 20 needs 230 rows, RSI 9
  about 200, EMA 200 about 2,300 (more than the cache holds, so it reads everything).
- ``None`` means "read the whole history" (a part this module does not know yet).

A stock with fewer rows than needed keeps all of them, so its answer is exactly the same.
"""

from __future__ import annotations

import math

from config import settings
from src.computation.indicators.resolver import ind
from src.conditions.nodes import (
    CompareNode,
    FieldNode,
    FuncNode,
    GroupNode,
    IndexNode,
    IndicatorNode,
    MathNode,
    Node,
    NumberNode,
    WindowNode,
)


def rows_needed(node: Node) -> int | None:
    """Rows (newest day included) the part needs per stock; None = the whole history."""
    match node:
        case NumberNode() | IndexNode():
            return 1  # an index is read from the benchmark table, by date
        case FieldNode():
            return 1 + node.days_ago
        case IndicatorNode():
            inner = 1 if node.source is None else rows_needed(node.source)
            own = _indicator_rows(node)
            if inner is None or own is None:
                return None
            return inner + own - 1 + node.days_ago
        case WindowNode():
            inner = rows_needed(node.source)
            return None if inner is None else inner + node.length - 1 + node.days_ago
        case MathNode() | CompareNode():
            both = _largest([rows_needed(node.left), rows_needed(node.right)])
            crossed = isinstance(node, CompareNode) and node.op.startswith("crossed")
            return None if both is None else both + int(crossed)  # a cross also reads yesterday
        case FuncNode():
            return rows_needed(node.arg)
        case GroupNode():
            return _largest([rows_needed(child) for child in node.children])
    return None


def _largest(counts: list[int | None]) -> int | None:
    return None if any(count is None for count in counts) else max(counts, default=1)


def _indicator_rows(node: IndicatorNode) -> int | None:
    """Rows one indicator reads to give its newest value (its source counts as 1 row)."""
    try:
        numbers = dict(ind(node.name, **node.params).params)  # the user's numbers + defaults
    except ValueError:
        return None  # not a registered indicator: let the evaluator report it
    length = numbers.get("length")
    match node.name:
        case "sma" | "wma" | "bollinger_bands":
            return length
        case "volatility" | "percent_change":
            return length + 1  # a change needs the day before the window too
        case "true_range":
            return 2
        case "rs_line":
            return 1  # divides today's source by today's benchmark close
        case "ema":
            return _smoothing_rows(2.0 / (length + 1), length)
        case "rsi":
            return 1 + _smoothing_rows(1.0 / length, length)  # a change, then Wilder smoothing
        case "atr":
            return 1 + _smoothing_rows(1.0 / length, length)  # true range reads the day before
        case "macd":
            slow = _smoothing_rows(2.0 / (numbers["slow"] + 1), numbers["slow"])
            fast = _smoothing_rows(2.0 / (numbers["fast"] + 1), numbers["fast"])
            signal = _smoothing_rows(2.0 / (numbers["signal"] + 1), numbers["signal"])
            return max(slow, fast) + signal - 1
    return None  # an indicator added later: read everything until it is listed here


def _smoothing_rows(alpha: float, min_periods: int) -> int:
    """Rows after which the weight of everything older is below the tolerance: (1 - alpha)^n."""
    tolerance = settings.SCAN_HISTORY_TOLERANCE
    if alpha >= 1.0:
        return min_periods
    return max(min_periods, math.ceil(math.log(tolerance) / math.log(1.0 - alpha)))
