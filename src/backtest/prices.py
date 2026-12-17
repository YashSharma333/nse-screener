"""The ten-year price file for backtests: reading it, and a token that says which build it is.

Built by ``run_pipeline.py --backtest-prices`` (``build_backtest_prices``), never by the nightly
job. It holds the adjusted price columns only, one batch of whole stocks per row group, so a
backtest streams it exactly like the indicator cache and never holds ten years of every stock.
"""

from __future__ import annotations

import json
from collections.abc import Iterator, Sequence
from datetime import date
from typing import Any

import pandas as pd
import pyarrow.compute as pc
import pyarrow.parquet as pq

from config import settings
from src.computation import cache_reader

MISSING_MESSAGE = "No backtest price file. Run: python run_pipeline.py --backtest-prices"


class BacktestPricesMissingError(FileNotFoundError):
    """There is no backtest price file yet; the message says which command builds it."""

    def __init__(self) -> None:
        super().__init__(MISSING_MESSAGE)


def iter_price_batches(
    columns: Sequence[str] | None = None,
    symbols: Sequence[str] | None = None,
    until: Any = None,
) -> Iterator[pd.DataFrame]:
    """The price file a batch of WHOLE stocks at a time, each batch sorted by symbol, then date.

    ``until``: leave out rows after this day (a backtest never sees prices after its end date).
    """
    path = settings.BACKTEST_PRICES_PATH
    if not path.exists():
        raise BacktestPricesMissingError
    yield from cache_reader.iter_stock_batches(
        columns=columns, symbols=symbols, until=until, cache_path=path
    )


def price_dates() -> list[date]:
    """Every trading date in the price file, oldest first (reads only the ``date`` column)."""
    path = settings.BACKTEST_PRICES_PATH
    if not path.exists():
        raise BacktestPricesMissingError
    column = pq.read_table(path, columns=["date"])["date"]
    unique = pd.to_datetime(pc.unique(column).to_pandas()).sort_values()
    return [stamp.date() for stamp in unique]


def prices_token() -> str:
    """Names this build of the file (modified time and the database's newest date).

    A run record keeps it, so a backtest can be tied to the prices it used.
    """
    path = settings.BACKTEST_PRICES_PATH
    if not path.exists():
        raise BacktestPricesMissingError
    newest = None
    meta = path.with_suffix(".meta.json")
    if meta.exists():
        newest = json.loads(meta.read_text(encoding="utf-8")).get("db_max_date")
    return f"{path.stat().st_mtime_ns}:{newest}"
