"""One stock's detail for the API, remembered in a small LRU.

Memory (1 GB server): a load reads only that one symbol. What is remembered is the plain-list
detail (at most ``API_HISTORY_DAYS_MAX`` bars of 6 columns plus 3 indicator lines), never a
DataFrame, and at most ``API_STOCK_CACHE_ENTRIES`` stocks (the measured size is in the comment of
that setting). At most ``API_STOCK_LOADS_MAX`` cold loads run at once. Every request slices the
remembered detail to its own ``days``, so a different ``days`` never reloads the stock.
"""

from __future__ import annotations

import re
import threading
from collections import OrderedDict
from typing import Any

import pandas as pd

from api import deps
from config import settings
from src.computation.stock_detail import DETAIL_INDICATORS, build_stock_detail

__all__ = [
    "UnknownSymbolError",
    "clean_symbol",
    "load_history",
    "stock_detail",
]

# NSE symbols: letters and digits, plus & (M&M), - (BAJAJ-AUTO) and _.
_SYMBOL = re.compile(r"[A-Z0-9&_-]+")

# Newest last: {(symbol, cache token): detail}.
_DETAILS: OrderedDict[tuple[str, tuple[float, str]], dict[str, Any]] = OrderedDict()
_DETAILS_LOCK = threading.Lock()  # guards the dict only (never held while reading the cache)


# KEEP: cold loads queue here so a burst of requests cannot hold many row groups in memory at once.
# Cache hits never take it. Sized once at import from API_STOCK_LOADS_MAX.
_LOAD_SLOTS = threading.BoundedSemaphore(max(1, settings.API_STOCK_LOADS_MAX))


class UnknownSymbolError(Exception):
    """The symbol is not in the cache; the API answers 404."""


def clean_symbol(text: str) -> str:
    """Strip and upper-case a symbol; ``ValueError`` if empty, too long or with odd characters."""
    symbol = text.strip().upper()
    if not symbol or len(symbol) > settings.API_SYMBOL_MAX_LENGTH or not _SYMBOL.fullmatch(symbol):
        raise ValueError(
            f"Symbol must be 1 to {settings.API_SYMBOL_MAX_LENGTH} letters, digits, &, - or _"
        )
    return symbol


def reset_stock_cache() -> None:
    """Forget every remembered stock (used by the tests)."""
    with _DETAILS_LOCK:
        _DETAILS.clear()


def load_history(symbol: str, specs: Any = DETAIL_INDICATORS) -> pd.DataFrame:
    """The history of one stock (only its rows are read) with ``specs`` as columns.

    Raises ``NoDataError`` without a cache and ``UnknownSymbolError`` for a symbol not in it.
    """
    if deps.cache_reader.latest_day() is None:
        raise deps.NoDataError
    with _LOAD_SLOTS:
        history = deps.cache_reader.load_with_indicators(specs, symbols=[symbol])
    if history.empty:
        raise UnknownSymbolError(symbol)
    return history


def _remembered(key: tuple[str, tuple[float, str]]) -> dict[str, Any] | None:
    with _DETAILS_LOCK:
        detail = _DETAILS.get(key)
        if detail is not None:
            _DETAILS.move_to_end(key)
        return detail


def _remember(key: tuple[str, tuple[float, str]], detail: dict[str, Any]) -> None:
    with _DETAILS_LOCK:
        _DETAILS[key] = detail
        _DETAILS.move_to_end(key)
        while len(_DETAILS) > max(1, settings.API_STOCK_CACHE_ENTRIES):
            _DETAILS.popitem(last=False)


def stock_detail(symbol: str, days: int) -> dict[str, Any]:
    """The detail of ``symbol`` with its newest ``days`` bars (``symbol`` already cleaned)."""
    if deps.cache_reader.latest_day() is None:
        raise deps.NoDataError
    key = (symbol, deps.cache_token())
    detail = _remembered(key)
    if detail is None:
        history = load_history(symbol)
        detail = build_stock_detail(history, settings.API_HISTORY_DAYS_MAX)
        del history
        if detail is None:
            raise UnknownSymbolError(symbol)
        _remember(key, detail)
    return {
        "symbol": symbol,
        "series": detail["series"],
        "bars": detail["bars"][-days:],
        "indicators": {name: line[-days:] for name, line in detail["indicators"].items()},
        "facts": detail["facts"],
    }
