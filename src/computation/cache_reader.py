"""Read-only access to the indicator cache (``indicators.parquet`` + ``indicators.meta.json``).

Why this module exists (CL-06): the dashboard must never write data. It used to call the cache
builder in ``src/db/data_service.py``, so a page load could query MySQL, recompute 1.5 million
rows and overwrite the cache. This file only READS. It imports pandas, pyarrow and settings and
nothing else: no ``src.db``, no ``src.ingestion``, no ``src.etl``. The cache is built only by
``python run_pipeline.py --update`` or ``--refresh-cache``.

Every function reads the cache path from ``settings`` when it runs (never at import time), so
the tests can point it at a temporary folder.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import json
import logging
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.dataset as ds
import pyarrow.parquet as pq

from config import settings
from src.computation.indicators.resolver import IndicatorSpec, ensure_columns

logger = logging.getLogger(__name__)

NO_CACHE_MESSAGE = "No indicator cache found. Run: python run_pipeline.py --update"


def _meta_path(cache_path: Path) -> Path:
    """The sidecar file always sits next to the cache with the suffix ``.meta.json``."""
    return cache_path.with_suffix(".meta.json")


def read_meta() -> dict[str, Any]:
    """Return the cache's metadata (schema version, ``db_max_date``, ...); ``{}`` if unreadable."""
    meta_path = _meta_path(settings.INDICATORS_CACHE_PATH)
    if not meta_path.exists():
        return {}
    try:
        return json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("Could not read %s: %s", meta_path, exc)
        return {}


def cache_token() -> tuple[float, str]:
    """A cheap token that changes when the cache is rebuilt: (cache file mtime, meta sha256).

    Callers (the UI and the API) keep results only while the token is unchanged. Reads the small
    meta file only, never the Parquet data. Missing files give ``0.0`` and ``"missing"``.
    """
    cache_path = settings.INDICATORS_CACHE_PATH
    meta_path = _meta_path(cache_path)

    mtime = 0.0
    if cache_path.exists():
        try:
            mtime = cache_path.stat().st_mtime
        except OSError:
            mtime = 0.0

    meta_hash = "missing"
    if meta_path.exists():
        try:
            meta_hash = hashlib.sha256(meta_path.read_bytes()).hexdigest()
        except OSError:
            meta_hash = "error"

    # The RS Rating file is written after the indicator cache: a scan that reads it must not
    # reuse an answer made before it changed (or while it was missing).
    with contextlib.suppress(OSError):  # no RS file: the token is what it was before one existed
        meta_hash += f":rs{settings.RS_RATING_CACHE_PATH.stat().st_mtime_ns}"
    return mtime, meta_hash


def read_data_date() -> str | None:
    """The trading day the cache was built for (``db_max_date`` in the metadata), or None."""
    return read_meta().get("db_max_date")


def date_literal(schema: Any, value: Any) -> Any:
    """Convert ``value`` to an Arrow scalar matching the type of the cache's ``date`` column.

    KEEP: Arrow does not compare ``date32`` columns with strings, so filters must use a value of
    the same type as the stored column (``date32`` normally; timestamp or string for older
    caches). Comparing with a plain string used to raise on every page load.
    """
    day = pd.Timestamp(value).date()
    field_type = schema.field("date").type
    if pa.types.is_date(field_type):
        return pa.scalar(day, type=field_type)
    if pa.types.is_timestamp(field_type):
        return pa.scalar(pd.Timestamp(day), type=field_type)
    return pa.scalar(day.isoformat(), type=pa.string())


def fill_missing_market_cap(snapshot: pd.DataFrame, history: pd.DataFrame) -> pd.DataFrame:
    """Fill empty ``market_cap`` in the latest rows with each symbol's last known value.

    Why: NSE's market cap arrives a few days after the price, so the newest session has none.
    ``history`` needs ``symbol``, ``date`` and ``market_cap`` columns; the snapshot is returned
    unchanged if they are missing.
    """
    needed = {"symbol", "date", "market_cap"}
    if snapshot.empty or not needed.issubset(snapshot.columns) or not needed.issubset(history):
        return snapshot
    known = history.dropna(subset=["market_cap"]).sort_values("date")
    last_known = known.groupby("symbol")["market_cap"].last()
    filled = snapshot.copy()
    filled["market_cap"] = filled["market_cap"].fillna(filled["symbol"].map(last_known))
    return filled


def _latest_day(cache_path: Path) -> Any:
    """The day to show: the metadata's date, or the newest date inside the file."""
    from_meta = read_data_date()
    if from_meta:
        return from_meta
    return pq.read_table(cache_path, columns=["date"])["date"].to_pandas().max()


def read_snapshot() -> tuple[pd.DataFrame, str]:
    """Latest session, one row per symbol, plus a short message for the page.

    A missing or unreadable cache gives an empty table and a message that says what to run.
    Nothing is ever written or rebuilt here.
    """
    cache_path = settings.INDICATORS_CACHE_PATH
    if not cache_path.exists():
        return pd.DataFrame(), NO_CACHE_MESSAGE

    try:
        day = _latest_day(cache_path)
        dataset = ds.dataset(cache_path, format="parquet")
        table = dataset.to_table(filter=ds.field("date") == date_literal(dataset.schema, day))
        snapshot = table.to_pandas()
        if not snapshot.empty:
            snapshot["date"] = pd.to_datetime(snapshot["date"]).dt.date
        if "market_cap" in snapshot.columns and snapshot["market_cap"].isna().any():
            # Only 3 narrow columns are read, so this stays light on memory.
            mcap_history = pq.read_table(cache_path, columns=["symbol", "date", "market_cap"])
            snapshot = fill_missing_market_cap(snapshot, mcap_history.to_pandas())
    except (OSError, pa.ArrowException) as exc:
        logger.warning("Could not read the indicator cache %s: %s", cache_path, exc)
        return pd.DataFrame(), f"The indicator cache is unreadable. {NO_CACHE_MESSAGE}"

    return snapshot, f"Parquet cache: {len(snapshot)} symbols (as of {day})"


def read_history(
    symbols: Sequence[str] | None, columns: Sequence[str] | None = None
) -> pd.DataFrame:
    """Rows of the given symbols (None = every stock), all cached dates, only the columns asked for.

    PyArrow applies the symbol filter and the column projection while reading, so the whole
    cache never has to fit in memory (16 GB machine). Empty if the cache is missing.
    """
    cache_path = settings.INDICATORS_CACHE_PATH
    if not cache_path.exists():
        return pd.DataFrame()

    projection = _with_keys(columns)

    try:
        dataset = ds.dataset(cache_path, format="parquet")
        wanted = None if symbols is None else ds.field("symbol").isin(list(symbols))
        table = dataset.to_table(columns=projection, filter=wanted)
    except (OSError, pa.ArrowException) as exc:
        logger.warning("Could not read the indicator cache %s: %s", cache_path, exc)
        return pd.DataFrame()

    history = table.to_pandas()
    if not history.empty:
        history["date"] = pd.to_datetime(history["date"]).dt.date
    return history


def _with_keys(columns: Sequence[str] | None) -> list[str] | None:
    """The columns to read, always with ``symbol`` and ``date`` first (None = every column)."""
    if columns is None:
        return None
    projection = list(dict.fromkeys(columns))
    # Callers always need to know which stock and which day a row belongs to.
    for position, required in enumerate(("symbol", "date")):
        if required not in projection:
            projection.insert(position, required)
    return projection


def _row_groups_holding(file: pq.ParquetFile, symbols: Sequence[str] | None) -> list[int]:
    """Row groups that can hold one of ``symbols`` (all of them when ``symbols`` is None).

    The cache is sorted by symbol, so each row group's min and max symbol (Parquet statistics)
    say whether a wanted stock can be inside. One stock is then one row group read, not 70.
    """
    groups = range(file.metadata.num_row_groups)
    if symbols is None:
        return list(groups)
    wanted = sorted(set(symbols))
    position = file.schema_arrow.get_field_index("symbol")
    kept = []
    for group in groups:
        stats = file.metadata.row_group(group).column(position).statistics
        if stats is None or not stats.has_min_max:
            kept.append(group)  # no statistics: read it to be safe
        elif any(stats.min <= symbol <= stats.max for symbol in wanted):
            kept.append(group)
    return kept


def iter_stock_batches(
    columns: Sequence[str] | None = None,
    symbols: Sequence[str] | None = None,
    until: Any = None,
    last_rows: int | None = None,
    cache_path: Path | None = None,
) -> Iterator[pd.DataFrame]:
    """The cache a batch of WHOLE stocks at a time, each batch sorted by symbol, then date.

    Why: every indicator and condition look-back works inside one stock, so working batch by
    batch gives the same answer as one table of every stock, with a fraction of the memory
    (the whole cache is about 500 MB in pandas; one batch is a few MB). The build writes one
    batch of stocks per Parquet row group; a stock that still spills into the next row group
    is carried over, so every stock is always yielded whole. Empty if the cache is missing.

    ``until``: leave out rows after this day. ``last_rows``: keep only each stock's newest
    rows (up to ``until``), for a one-day scan that needs only that much history.
    ``cache_path``: read another file built the same way (the backtest price file); the default
    is the indicator cache.
    """
    cache_path = settings.INDICATORS_CACHE_PATH if cache_path is None else cache_path
    if not cache_path.exists():
        return
    try:
        file = pq.ParquetFile(cache_path)
        groups = _row_groups_holding(file, symbols)
    except (OSError, pa.ArrowException) as exc:
        logger.warning("Could not read the indicator cache %s: %s", cache_path, exc)
        return
    wanted = None if symbols is None else pa.array(sorted(set(symbols)))
    last_day = None if until is None else date_literal(file.schema_arrow, until)
    pending: list[pa.Table] = []  # row groups read but not yielded yet
    pending_rows = 0
    for group in groups:
        table = file.read_row_group(group, columns=_with_keys(columns))
        if wanted is not None:
            table = table.filter(pc.is_in(table["symbol"], value_set=wanted))
        if last_day is not None:
            table = table.filter(pc.less_equal(table["date"], last_day))
        pending.append(table)
        pending_rows += table.num_rows
        if pending_rows < settings.CACHE_BATCH_ROWS:
            continue
        batch = _sorted(pa.concat_tables(pending))
        if batch.num_rows == 0:
            pending, pending_rows = [], 0
            continue
        # Hold back the last stock: its rows may continue in the next row group.
        is_last = pc.equal(batch["symbol"], batch["symbol"][batch.num_rows - 1])
        held = batch.filter(is_last)
        pending, pending_rows = [held], held.num_rows
        if held.num_rows < batch.num_rows:
            yield _tidy(_newest(batch.filter(pc.invert(is_last)), last_rows))
    rest = pa.concat_tables(pending) if pending else None
    if rest is not None and rest.num_rows:
        yield _tidy(_newest(_sorted(rest), last_rows))


def _newest(table: pa.Table, last_rows: int | None) -> pa.Table:
    """Each stock's newest ``last_rows`` rows (all of them when None); the table is sorted."""
    if last_rows is None or table.num_rows == 0:
        return table
    count = table.num_rows
    starts = np.ones(count, dtype=bool)  # True on each stock's first row
    if count > 1:
        symbols = table["symbol"]
        changed = pc.not_equal(symbols.slice(1), symbols.slice(0, count - 1))
        starts[1:] = changed.to_numpy(zero_copy_only=False)
    first_rows = np.flatnonzero(starts)
    ends = np.append(first_rows[1:], count)  # one past each stock's last row
    rows_after = ends[np.cumsum(starts) - 1] - np.arange(count)  # 1 on a stock's newest row
    if (rows_after <= last_rows).all():
        return table
    return table.filter(pa.array(rows_after <= last_rows))


def _sorted(table: pa.Table) -> pa.Table:
    """Rows by stock, then day (the indicator functions need it); sorted in Arrow, which is
    several times faster than sorting the pandas table."""
    return table.sort_by([("symbol", "ascending"), ("date", "ascending")])


def _tidy(table: pa.Table) -> pd.DataFrame:
    """The batch as pandas: dates as ``datetime.date``, symbols as plain Python strings."""
    batch = table.drop_columns(["symbol"]).to_pandas()
    # Plain Python strings: every indicator groups by symbol, and converting an Arrow string
    # column to NumPy on each of those calls was a large share of a scan's time.
    # dtype=object is needed: pandas would otherwise turn the strings back into an Arrow column.
    symbols = pd.Series(table["symbol"].to_numpy(zero_copy_only=False), dtype=object)
    batch.insert(table.column_names.index("symbol"), "symbol", symbols)
    dates = batch["date"]
    # A date32 column already arrives as datetime.date objects; convert only other types.
    if len(dates) and not isinstance(dates.iloc[0], dt.date):
        batch["date"] = pd.to_datetime(dates).dt.date
    return batch


def saved_columns() -> list[str]:
    """The column names stored in the cache ([] when there is no cache)."""
    cache_path = settings.INDICATORS_CACHE_PATH
    if not cache_path.exists():
        return []
    try:
        return list(pq.read_schema(cache_path).names)
    except (OSError, pa.ArrowException) as exc:
        logger.warning("Could not read the indicator cache %s: %s", cache_path, exc)
        return []


def latest_day() -> Any:
    """The newest trading day in the cache (from the meta file, else from the file), or None."""
    cache_path = settings.INDICATORS_CACHE_PATH
    if not cache_path.exists():
        return None
    day = _latest_day(cache_path)
    return None if day is None else pd.Timestamp(day).date()


def read_rs_rating(symbols: Sequence[str] | None = None) -> pd.DataFrame:
    """Every stored RS Rating (``symbol``, ``date``, ``rs_rating``); empty if there is no file.

    Written by the cache build (``data/processed/rs_rating.parquet``), after the stock cache.
    ``symbols`` limits the read to those stocks (a pushed-down filter: one stock's explanation
    must not load every stock's ratings).
    """
    columns = ["symbol", "date", "rs_rating"]
    path = settings.RS_RATING_CACHE_PATH
    if not path.exists():
        return pd.DataFrame(columns=columns)
    try:
        filters = None if symbols is None else [("symbol", "in", list(symbols))]
        rs = pd.read_parquet(path, filters=filters)
    except (OSError, pa.ArrowException) as exc:
        logger.warning("Could not read the RS Rating file %s: %s", path, exc)
        return pd.DataFrame(columns=columns)
    rs["date"] = pd.to_datetime(rs["date"]).dt.date
    return rs[columns]


def read_benchmarks() -> pd.DataFrame:
    """Every stored index close (``index_code``, ``date``, ``close``); empty if there is no file.

    Written by the cache build (``data/processed/benchmarks.parquet``). The UI never opens MySQL,
    so the condition engine's index part reads its closes from here.
    """
    path = settings.BENCHMARKS_CACHE_PATH
    if not path.exists():
        return pd.DataFrame(columns=["index_code", "date", "close"])
    try:
        benchmarks = pd.read_parquet(path)
    except (OSError, pa.ArrowException) as exc:
        logger.warning("Could not read the benchmarks file %s: %s", path, exc)
        return pd.DataFrame(columns=["index_code", "date", "close"])
    benchmarks["date"] = pd.to_datetime(benchmarks["date"]).dt.date
    return benchmarks


def load_with_indicators(
    specs: Iterable[IndicatorSpec],
    symbols: Sequence[str] | None = None,
    dates: Sequence[Any] | None = None,
) -> pd.DataFrame:
    """The price columns plus one column per spec, for only the stocks and days asked for.

    A spec whose column is saved in the cache is read from the file; any other is computed here
    through the resolver. Nothing is ever written back. ``symbols`` limits which stocks are read
    (None = all). ``dates`` limits the rows returned, but the calculation still uses every cached
    day of those stocks, because an average on day ``t`` needs the days before it. Empty if the
    cache is missing.

    Note: a computed EMA, RSI or ATR starts from the first cached row, so it can differ in the
    far decimals from a value computed from the full database history.

    Memory: the work runs one batch of whole stocks at a time (``iter_stock_batches``) and only
    the asked-for rows are kept, so ``dates=[latest]`` over every stock stays small.
    """
    specs = list(specs)
    cache_path = settings.INDICATORS_CACHE_PATH
    if not cache_path.exists():
        return pd.DataFrame()

    saved = set(pq.read_schema(cache_path).names)
    wanted = [name for name in settings.CACHE_BASE_COLUMNS if name in saved]
    wanted += [spec.column for spec in specs if spec.column in saved]
    days = None if dates is None else {pd.Timestamp(day).date() for day in dates}

    pieces = []
    for batch in iter_stock_batches(columns=wanted, symbols=symbols):
        batch = ensure_columns(batch, specs)
        if days is not None:
            batch = batch[batch["date"].isin(days)]
        if not batch.empty:
            pieces.append(batch)
    if not pieces:
        return pd.DataFrame()
    return pd.concat(pieces, ignore_index=True)


__all__ = [
    "NO_CACHE_MESSAGE",
    "date_literal",
    "fill_missing_market_cap",
    "iter_stock_batches",
    "latest_day",
    "load_with_indicators",
    "read_benchmarks",
    "read_data_date",
    "read_history",
    "read_meta",
    "read_snapshot",
    "saved_columns",
]
