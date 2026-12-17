"""Market Data Service Layer.

=========================
Handles querying market data from MySQL with proactive error handling,
caching with pre-computed Parquet files and sidecar metadata,
technical indicator computations, corporate action adjustments,
and benchmark data retrieval.
"""

from __future__ import annotations

import bisect
import json
import logging
import tempfile
from collections.abc import Sequence
from datetime import date
from pathlib import Path
from typing import Any

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from sqlalchemy import select, text
from sqlalchemy.exc import SQLAlchemyError

from config import settings
from config.settings import INDICATOR_HISTORY_YEARS, INDICATOR_WARMUP_BARS
from src.computation.cache_reader import date_literal, fill_missing_market_cap
from src.computation.indicators import INDICATORS_SCHEMA_VERSION
from src.computation.indicators.resolver import ensure_columns
from src.db.models import DailyPrice
from src.db.session import check_connection, engine
from src.etl.adjusted_prices import adjusted_prices
from src.ingestion.renames import RenameChains, build_rename_chains, join_renamed_stocks

logger = logging.getLogger(__name__)


class CacheBuildError(RuntimeError):
    """The indicator cache could not be built or written; the old cache file is left as it was.

    Raised instead of returning an empty table or logging and carrying on, so ``--update`` and
    ``--refresh-cache`` stop with a non-zero exit code (issue #164).
    """


PRICE_COLUMNS_READ = (
    "id", "symbol", "date", "series", "isin", "open", "high", "low", "close", "volume",
    "prev_close", "market_cap",
)  # fmt: skip
NUMERIC_COLUMNS = ("open", "high", "low", "close", "volume", "prev_close")


def _read_prices(
    conn: Any, names: Sequence[str] | None, start: date | None, end: date | None
) -> pd.DataFrame:
    """Raw daily_prices rows of ``names`` (all stocks when None) between ``start`` and ``end``,
    sorted by symbol and date, with real dates and numbers."""
    table = DailyPrice.__table__
    query = select(*(table.c[name] for name in PRICE_COLUMNS_READ))
    if names is not None:
        query = query.where(table.c.symbol.in_(list(names)))
    if start is not None:
        query = query.where(table.c.date >= start)
    if end is not None:
        query = query.where(table.c.date <= end)
    frame = pd.read_sql(query.order_by(table.c.symbol, table.c.date), conn)
    frame["date"] = pd.to_datetime(frame["date"]).dt.date
    for column in NUMERIC_COLUMNS:
        frame[column] = pd.to_numeric(frame[column], errors="coerce")
    return frame


def _cache_window(
    conn: Any, history_years: int | None
) -> tuple[date | None, date | None, date | None, int]:
    """(newest date, first kept date, first date to read, warm-up bars) of the cache build.

    The build reads ``INDICATOR_WARMUP_BARS`` trading days before the kept window, so every
    kept row has complete long averages. A failed lookup stops the build: it used to fall back
    to reading every date, ten years in one DataFrame (issue #171).
    """
    try:
        max_value = conn.execute(text("SELECT MAX(date) FROM daily_prices")).scalar()
        if max_value is None:
            return None, None, None, 0
        max_date = pd.Timestamp(max_value).date()
        if history_years is None or history_years <= 0:
            return max_date, None, None, 0
        try:
            cutoff = max_date.replace(year=max_date.year - history_years)
        except ValueError:  # 29 February
            cutoff = max_date.replace(year=max_date.year - history_years, day=28)
        rows = conn.execute(
            text("SELECT DISTINCT date FROM daily_prices WHERE date <= :max_date ORDER BY date"),
            {"max_date": max_date},
        ).fetchall()
    except (SQLAlchemyError, pd.errors.DatabaseError) as exc:
        raise CacheBuildError(f"Could not work out the cache window: {exc}") from exc
    all_dates = [pd.Timestamp(r[0]).date() for r in rows]
    cut = bisect.bisect_left(all_dates, cutoff)
    needed = max(INDICATOR_WARMUP_BARS, settings.INDICATOR_MIN_WARMUP_BARS)
    first = max(0, cut - needed)
    first_read = all_dates[first] if all_dates else cutoff
    return max_date, cutoff, first_read, cut - first


def _symbol_batches(
    conn: Any, start: date | None, end: date, chains: RenameChains, size: int
) -> list[list[str]]:
    """Every stored name in the window, in batches of at most ``size`` stocks.

    All names of one renamed stock go into the same batch, so the rename join decides exactly as
    it would on the whole table. Batches follow the current names in alphabetical order.
    """
    query = text(
        "SELECT DISTINCT symbol FROM daily_prices WHERE date <= :end"
        + (" AND date >= :start" if start is not None else "")
    )
    params = {"end": end, **({"start": start} if start is not None else {})}
    names = [row[0] for row in conn.execute(query, params)]
    families: dict[str, list[str]] = {}
    for name in sorted(names):
        families.setdefault(chains.get_current(name), []).append(name)
    keys = sorted(families)
    return [
        [name for key in keys[i : i + size] for name in families[key]]
        for i in range(0, len(keys), size)
    ]


def get_db_cache_metadata(connection: Any = None) -> dict[str, Any]:
    """Query current database state for cache validation."""
    if connection is None and not check_connection():
        return {}

    def _query(conn: Any) -> dict[str, Any]:
        db_max = conn.execute(text("SELECT MAX(date) FROM daily_prices")).scalar()
        adj_res = conn.execute(
            text("SELECT COUNT(*), MAX(detected_at) FROM adj_factors")
        ).fetchone()
        adj_count = adj_res[0] if adj_res else 0
        adj_max_detected = str(adj_res[1]) if adj_res and adj_res[1] else None

        bench_max = conn.execute(
            text("SELECT MAX(date) FROM benchmark_prices WHERE index_code = :code"),
            {"code": settings.BENCHMARK_INDEX_CODE},
        ).scalar()

        return {
            "db_max_date": str(db_max) if db_max else None,
            "adj_factors_count": int(adj_count),
            "adj_factors_max_detected_at": adj_max_detected,
            "benchmark_max_date": str(bench_max) if bench_max else None,
            "indicators_schema_version": INDICATORS_SCHEMA_VERSION,
            "indicator_history_years": INDICATOR_HISTORY_YEARS,
        }

    try:
        if connection is not None:
            return _query(connection)
        with engine.connect() as conn:
            return _query(conn)
    except Exception as exc:
        logger.warning("Could not query DB cache metadata: %s", exc)
        return {}


def compute_market_indicators(raw_df: pd.DataFrame) -> pd.DataFrame:
    """The cache table: the price columns plus the approved indicator list, nothing else.

    Why: every other indicator is computed when it is asked for (``cache_reader``), so the cache
    stays small. Rows are sorted by symbol, then date, because the indicator functions never sort.
    """
    if raw_df.empty:
        return raw_df
    return ensure_columns(base_prices_table(raw_df), settings.PRECOMPUTED_INDICATORS)


def base_prices_table(raw_df: pd.DataFrame) -> pd.DataFrame:
    """The price columns of the cache and nothing else, sorted by symbol, then date."""
    if raw_df.empty:
        return raw_df
    base = [name for name in settings.CACHE_BASE_COLUMNS if name in raw_df.columns]
    return raw_df[base].sort_values(["symbol", "date"], kind="stable").reset_index(drop=True)


def save_benchmarks_parquet(path: Path | None = None) -> None:
    """Write every stored index close (index_code, date, close) to the small benchmarks file.

    Why: the dashboard and the condition engine may not open MySQL, but an index part such as
    "NIFTY 500 close" needs those closes. The file is tiny, so all indexes are written.
    """
    path = path or settings.BENCHMARKS_CACHE_PATH
    try:
        with engine.connect() as conn:
            query = text("SELECT index_code, date, close FROM benchmark_prices")
            benchmarks = pd.read_sql(query, conn)
    except Exception as exc:  # the benchmarks are optional: the stock cache is still good
        logger.warning("Could not read benchmark prices for %s: %s", path, exc)
        return
    if benchmarks.empty:
        return

    benchmarks["date"] = pd.to_datetime(benchmarks["date"]).dt.date
    benchmarks["close"] = pd.to_numeric(benchmarks["close"], errors="coerce")
    benchmarks = benchmarks.sort_values(["index_code", "date"]).reset_index(drop=True)

    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".tmp")
    benchmarks.to_parquet(tmp_path, index=False, engine="pyarrow")
    tmp_path.replace(path)
    logger.info("Saved %d benchmark rows to %s", len(benchmarks), path)


def build_rs_rating_cache() -> Path | None:
    """Rank every EQ stock against the others, each day, and save the 1 to 99 ratings.

    Reads only ``symbol``, ``date``, ``series`` and ``close`` of the finished stock cache, a batch
    of whole stocks at a time, and keeps one small score per stock-day (about 1.7 million rows
    for two years of 3,400 stocks). Returns the file's path, or None (and removes an old file)
    when no day has enough scored stocks. The file is written to a temp name first, then renamed.
    """
    from src.computation import cache_reader
    from src.computation.rs_rating import rs_rating, rs_score

    path = settings.RS_RATING_CACHE_PATH
    parts: list[pd.DataFrame] = []
    for batch in cache_reader.iter_stock_batches(columns=["symbol", "date", "series", "close"]):
        eq = batch[batch["series"] == "EQ"]
        if eq.empty:
            continue
        score = rs_score(eq)
        # datetime64 and float32 keep two years of 3,400 stocks small (a Python date is 48 bytes)
        scored = pd.DataFrame(
            {
                "symbol": eq["symbol"].astype(str),
                "date": pd.to_datetime(eq["date"]),
                "score": score.astype("float32"),
            }
        )
        parts.append(scored[scored["score"].notna()])
    scores = pd.concat(parts, ignore_index=True) if parts else pd.DataFrame()
    if scores.empty:
        path.unlink(missing_ok=True)
        return None
    scores["rs_rating"] = rs_rating(scores).astype("float32")
    rated = scores[scores["rs_rating"].notna()]
    if rated.empty:
        path.unlink(missing_ok=True)
        return None
    rated = rated[["symbol", "date", "rs_rating"]].sort_values(["symbol", "date"])
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(".tmp")
    rated.to_parquet(tmp_path, index=False, engine="pyarrow")
    tmp_path.replace(path)
    logger.info("Saved %d RS Rating rows to %s", len(rated), path)
    return path


def build_backtest_prices() -> Path:
    """Build the ten-year price file for backtests: every adjusted day of every stock.

    The indicator cache keeps two years, too little for a backtest with 252-day indicators. This
    file has the price columns only (the engine computes indicators from them with the same
    calculators the cache used), one batch of whole stocks per row group, written atomically.
    It is built on request (``run_pipeline.py --backtest-prices``), never by the nightly job.
    """
    path = settings.BACKTEST_PRICES_PATH
    _snapshot, rows, message = _build_cache_in_batches(path, None, with_indicators=False)
    if rows == 0:
        raise CacheBuildError(f"No price rows for the backtest price file ({message}).")
    logger.info("Backtest price file built: %s", message)
    return path


def refresh_rs_rating_cache() -> None:
    """Build the RS Rating file; if that fails, remove the old one and carry on.

    The ratings are optional like the benchmarks (the stock cache is still good), but an old file
    has no row for the newest day, so keeping it would make every rating unknown without a word.
    """
    try:
        build_rs_rating_cache()
    except Exception as exc:
        settings.RS_RATING_CACHE_PATH.unlink(missing_ok=True)
        logger.warning("Could not build the RS Rating file (the old one was removed): %s", exc)


def _write_meta(meta_path: Path, meta: dict[str, Any], row_count: int) -> None:
    """Write the cache's sidecar metadata atomically (temp file, then rename)."""
    meta = dict(meta)
    meta["row_count"] = row_count
    meta["indicators_schema_version"] = INDICATORS_SCHEMA_VERSION
    meta.setdefault("indicator_history_years", INDICATOR_HISTORY_YEARS)
    tmp_meta = meta_path.with_suffix(".tmp.json")
    with tmp_meta.open("w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)
    tmp_meta.replace(meta_path)


def _build_cache_in_batches(
    cache_path: Path, history_years: int | None, *, with_indicators: bool = True
) -> tuple[pd.DataFrame, int, str]:
    """Build the indicator cache a batch of stocks at a time; return (snapshot, rows, message).

    Why batches: the whole 2-year window of every stock in one DataFrame needed about 1 GB
    (issue #166). Each batch is read, joined for renames, adjusted and computed on its own (all
    cached indicators look at one stock only), then saved as a temporary part file. The parts
    are streamed into one Parquet file with one set of column types (an int column in one part
    and a float column in another become float, as a one-go build would make them) and swapped
    in atomically, so readers never see half a file.

    ``with_indicators=False`` keeps only the price columns (the backtest price file).
    """
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    snapshots: list[pd.DataFrame] = []
    rows = 0
    with tempfile.TemporaryDirectory(dir=cache_path.parent, prefix="indicators_build_") as work:
        parts: list[Path] = []
        try:
            with engine.connect() as conn:
                max_date, cutoff, first_read, warmup_bars = _cache_window(conn, history_years)
                if max_date is None:
                    return pd.DataFrame(), 0, "MySQL connected, but table 'daily_prices' is empty."
                events = pd.read_sql(text("SELECT symbol, date, factor FROM adj_factors"), conn)
                events["factor"] = pd.to_numeric(events["factor"], errors="coerce")
                events["date"] = pd.to_datetime(events["date"]).dt.date
                renames = pd.read_sql(
                    text("SELECT old_symbol, new_symbol, effective_date FROM symbol_changes"), conn
                )
                chains = build_rename_chains(renames.to_dict("records"))
                batches = _symbol_batches(
                    conn, first_read, max_date, chains, settings.CACHE_BUILD_BATCH_SYMBOLS
                )
                for number, names in enumerate(batches):
                    raw = _read_prices(conn, names, first_read, max_date)
                    raw, batch_events = join_renamed_stocks(
                        raw, events[events["symbol"].isin(names)], chains
                    )
                    adjusted = adjusted_prices(raw, batch_events)
                    table = (
                        compute_market_indicators(adjusted)
                        if with_indicators
                        else base_prices_table(adjusted)
                    )
                    if cutoff is not None and not table.empty:
                        table = table[table["date"] >= cutoff]
                    if table.empty:
                        continue
                    part = Path(work) / f"part_{number:05d}.parquet"
                    table.to_parquet(part, index=False, engine="pyarrow")
                    parts.append(part)
                    snapshots.append(get_latest_market_snapshot(table))
                    rows += len(table)
        except (SQLAlchemyError, pd.errors.DatabaseError) as exc:
            raise CacheBuildError(f"Reading prices for the indicator cache failed: {exc}") from exc
        if not parts:
            return pd.DataFrame(), 0, "No price rows in the cache window."

        schema = pa.unify_schemas(
            [pq.read_schema(part).remove_metadata() for part in parts], promote_options="permissive"
        )
        tmp_file = Path(work) / "indicators.parquet"
        try:
            with pq.ParquetWriter(tmp_file, schema) as writer:
                for part in parts:
                    table = pq.read_table(part).replace_schema_metadata(None).cast(schema)
                    writer.write_table(table, row_group_size=50000)
            tmp_file.replace(cache_path)  # same folder: an atomic swap
        except (OSError, pa.ArrowException) as exc:
            raise CacheBuildError(f"Writing the indicator cache failed: {exc}") from exc

    meta = get_db_cache_metadata()
    if not with_indicators:
        meta["kind"] = "backtest_prices"
        meta["indicator_history_years"] = None  # every year there is, not a rolling window
    if cutoff is not None:
        meta["indicator_history_years"] = history_years
        meta["history_window_start"] = str(cutoff)
        meta["history_window_end"] = str(max_date)
        meta["warmup_bars"] = warmup_bars
    try:
        _write_meta(cache_path.with_suffix(".meta.json"), meta, rows)
    except OSError as exc:
        raise CacheBuildError(f"Writing the cache meta file failed: {exc}") from exc
    snapshot = pd.concat(snapshots, ignore_index=True).sort_values("symbol").reset_index(drop=True)
    message = f"MySQL live: built {rows:,} rows for {len(snapshot)} symbols up to {max_date}"
    logger.info("Saved %d indicator rows to %s (%d batches)", rows, cache_path, len(parts))
    return snapshot, rows, message


def get_latest_market_snapshot(with_indicators_df: pd.DataFrame) -> pd.DataFrame:
    """Extracts the most recent trading session row for each symbol."""
    if with_indicators_df.empty:
        return pd.DataFrame()

    latest = (
        with_indicators_df.sort_values(by=["symbol", "date"])
        .groupby("symbol", as_index=False)
        .last()
    )
    return latest


def load_indicator_snapshot(
    force_refresh: bool = False,
    cache_path: Path | None = None,
    snapshot_only: bool = False,
    history_years: int | None = INDICATOR_HISTORY_YEARS,
) -> tuple[pd.DataFrame, pd.DataFrame, bool, str]:
    """Unified data loader returning the latest market snapshot and full history.

    Verifies freshness against indicators.meta.json and current database metrics
    (db_max_date, adj_factors_count, adj_factors_max_detected_at, benchmark_max_date,
    indicators_schema_version, indicator_history_years).
    Recomputes and updates cache if any metric differs.
    When snapshot_only=True, loads ONLY the latest date rows via PyArrow dataset filter.
    """
    cache_path = cache_path or settings.INDICATORS_CACHE_PATH
    meta_path = cache_path.with_suffix(".meta.json")

    # 1. Check if cache and metadata exist and are fresh
    if not force_refresh and cache_path.exists() and meta_path.exists():
        try:
            with meta_path.open("r", encoding="utf-8") as f:
                meta = json.load(f)

            schema_ver = meta.get("indicators_schema_version")
            cached_years = meta.get("indicator_history_years")
            years_match = (
                (history_years is None) or (cached_years is None) or (cached_years == history_years)
            )
            if schema_ver == INDICATORS_SCHEMA_VERSION and years_match:
                is_fresh = False
                is_live = False
                if check_connection():
                    is_live = True
                    db_meta = get_db_cache_metadata()
                    years_fresh = (
                        (cached_years is None)
                        or (db_meta.get("indicator_history_years") is None)
                        or (db_meta.get("indicator_history_years") == cached_years)
                    )
                    is_fresh = (
                        db_meta.get("db_max_date") == meta.get("db_max_date")
                        and db_meta.get("adj_factors_count") == meta.get("adj_factors_count")
                        and db_meta.get("adj_factors_max_detected_at")
                        == meta.get("adj_factors_max_detected_at")
                        and db_meta.get("benchmark_max_date") == meta.get("benchmark_max_date")
                        and years_fresh
                    )
                else:
                    # Offline: return cache as best-effort
                    is_fresh = True
                    is_live = False

                if is_fresh:
                    max_cache_date = meta.get("db_max_date")

                    if snapshot_only:
                        import pyarrow.dataset as ds
                        import pyarrow.parquet as pq

                        if not max_cache_date:
                            dates_tbl = pq.read_table(cache_path, columns=["date"])
                            max_cache_date = dates_tbl["date"].to_pandas().max()

                        dataset = ds.dataset(cache_path, format="parquet")
                        latest = date_literal(dataset.schema, max_cache_date)
                        table = dataset.to_table(filter=ds.field("date") == latest)
                        snapshot = table.to_pandas()
                        if not snapshot.empty and "date" in snapshot.columns:
                            snapshot["date"] = pd.to_datetime(snapshot["date"]).dt.date
                        if "market_cap" in snapshot.columns and snapshot["market_cap"].isna().any():
                            # Only 3 narrow columns are read, so this stays light on memory.
                            mcap_history = pq.read_table(
                                cache_path, columns=["symbol", "date", "market_cap"]
                            ).to_pandas()
                            snapshot = fill_missing_market_cap(snapshot, mcap_history)
                        tag = " (Offline)" if not is_live else ""
                        msg = (
                            f"Parquet Cache{tag}: {len(snapshot)} symbols (as of {max_cache_date})"
                        )
                        return snapshot, pd.DataFrame(), is_live, msg

                    cached_df = pd.read_parquet(cache_path)
                    if not cached_df.empty and "date" in cached_df.columns:
                        cached_df["date"] = pd.to_datetime(cached_df["date"]).dt.date
                        max_cache_date = cached_df["date"].max()
                        snapshot = get_latest_market_snapshot(cached_df)
                        tag = " (Offline)" if not is_live else ""
                        msg = (
                            f"Parquet Cache{tag}: {len(snapshot)} symbols (as of {max_cache_date})"
                        )
                        return snapshot, cached_df, is_live, msg
        except Exception as exc:
            logger.warning("Error reading Parquet cache or metadata (%s), recomputing...", exc)

    # 2. Rebuild from MySQL, a batch of stocks at a time (issue #166)
    if not check_connection():
        logger.warning("MySQL connection unavailable and no fresh cache: nothing to build.")
        return pd.DataFrame(), pd.DataFrame(), False, "MySQL offline. Verify database credentials."
    snapshot, rows, status_msg = _build_cache_in_batches(cache_path, history_years)
    if rows:
        save_benchmarks_parquet()
        refresh_rs_rating_cache()
    if snapshot_only or not rows:
        return snapshot, pd.DataFrame(), True, status_msg
    full = pd.read_parquet(cache_path)  # only callers that ask for the whole table pay for it
    full["date"] = pd.to_datetime(full["date"]).dt.date
    return snapshot, full, True, status_msg
