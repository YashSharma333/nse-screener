"""
Benchmark Index Ingestion Layer
===============================
Fetches official historical index closing prices for standard benchmark series:
  - NIFTY 50
  - NIFTY 100
  - NIFTY MIDCAP 150
  - NIFTY SMALLCAP 250
  - NIFTY 500

Downloads index closes from the official NSE archive (NSEIndexSource).
"""

from __future__ import annotations

import io
import logging
import time
from collections.abc import Sequence
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from config import settings
from src.common.dates import parse_nse_date
from src.common.db import use_session
from src.common.trading_calendar import (
    BENCHMARK,
    get_trading_dates,
    load_non_trading_days,
    record_missing_file,
)
from src.db.models import BenchmarkPrice
from src.db.upsert import upsert_rows
from src.ingestion import nse_files
from src.ingestion.nse_files import BadFile, FetchFailed, NoFile

logger = logging.getLogger("src.ingestion.benchmark")


# The cache folder and the non-trading-days file are defined once, in config/settings.py.

# Canonical index names as stored in the database
NIFTY_50 = "NIFTY 50"
NIFTY_100 = "NIFTY 100"
NIFTY_MIDCAP_150 = "NIFTY MIDCAP 150"
NIFTY_SMALLCAP_250 = "NIFTY SMALLCAP 250"
NIFTY_500 = "NIFTY 500"
NIFTY_NEXT_50 = "NIFTY NEXT 50"
NIFTY_200 = "NIFTY 200"
NIFTY_MIDCAP_100 = "NIFTY MIDCAP 100"
NIFTY_SMALLCAP_100 = "NIFTY SMALLCAP 100"
NIFTY_TOTAL_MARKET = "NIFTY TOTAL MARKET"

INDEX_NAME_NORMALIZATION: dict[str, str] = {
    "nifty 50": NIFTY_50,
    "nifty 100": NIFTY_100,
    "nifty midcap 150": NIFTY_MIDCAP_150,
    "nifty smallcap 250": NIFTY_SMALLCAP_250,
    "nifty 500": NIFTY_500,
    "nifty next 50": NIFTY_NEXT_50,
    "nifty 200": NIFTY_200,
    "nifty midcap 100": NIFTY_MIDCAP_100,
    "nifty smallcap 100": NIFTY_SMALLCAP_100,
    "nifty total market": NIFTY_TOTAL_MARKET,
}


def canonical_index_code(code: str) -> str:
    """Normalize input index codes to the canonical database stored format.

    Examples:
        'NIFTY_500' -> 'NIFTY 500'
        'nifty 500' -> 'NIFTY 500'
        'NIFTY 500' -> 'NIFTY 500'
    """
    cleaned = code.strip().replace("_", " ")
    return INDEX_NAME_NORMALIZATION.get(cleaned.lower(), cleaned.upper())


# NSE wrote some 2023 index files month-first.
MONTH_FIRST_FORMATS = ("%m-%d-%Y",)


def _file_date_matches(raw: object, day_first: date | None, requested: date) -> bool:
    """True if the file's own date is the requested day.

    Why both orders: NSE wrote some 2023 index files month-first ('04-06-2023' for
    6 April). We read day-first normally and fall back to month-first only when that
    fails to match, so a file for any other day is still rejected.
    """
    if day_first == requested:
        return True
    return parse_nse_date(raw, MONTH_FIRST_FORMATS) == requested


def _ensure_cache_dir() -> Path:
    """Ensure benchmark cache directory exists on demand."""
    settings.BENCHMARK_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return settings.BENCHMARK_CACHE_DIR


class NSEIndexSource:
    """Primary source: official NSE daily index archive (ind_close_all_DDMMYYYY.csv).

    Downloads go through ``nse_files.fetch`` (the one NSE client: shared session, headers and
    retry rules).
    """

    def _url(self, d: date) -> str:
        return f"https://nsearchives.nseindia.com/content/indices/ind_close_all_{d.strftime('%d%m%Y')}.csv"

    def _remember_no_file(self, d: date, reason: str) -> None:
        """Record d as non-trading, unless it is recent (NSE may not have published yet)."""
        if record_missing_file(BENCHMARK, d):
            logger.debug("Benchmark %s for %s: marked non-trading day", reason, d)
        else:
            logger.info("Benchmark %s for recent date %s: not cached, will retry", reason, d)

    def fetch_prices(self, d: date, *, refetch: bool = False) -> dict[str, float] | None:
        """Index closes of day ``d`` by canonical code (None: no file).

        ``refetch``: ignore the day's Parquet cache and download again. A day cached before an
        index was added to the map holds only the old indices; this widens it.
        """
        # Check non-trading days cache
        if d in load_non_trading_days(BENCHMARK):
            return None

        cache_dir = _ensure_cache_dir()
        cache_file = cache_dir / f"{d.isoformat()}.parquet"
        if cache_file.exists() and not refetch:
            try:
                cdf = pd.read_parquet(cache_file)
                if "date" in cdf.columns:
                    cached_dates = cdf["date"].dropna()
                    if not cached_dates.empty:
                        cached_d = parse_nse_date(cached_dates.iloc[0], dayfirst=True)
                        if cached_d is not None and cached_d != d:
                            logger.warning(
                                "Cached benchmark parquet for %s has mismatched date %s "
                                "— unlinking",
                                d,
                                cached_d,
                            )
                            cache_file.unlink(missing_ok=True)
                        else:
                            return dict(zip(cdf["index_code"], cdf["close"], strict=False))
                    else:
                        return dict(zip(cdf["index_code"], cdf["close"], strict=False))
                else:
                    return dict(zip(cdf["index_code"], cdf["close"], strict=False))
            except Exception as e:
                logger.warning("Corrupt benchmark cache %s: %s", cache_file, e)

        url = self._url(d)
        try:
            raw = nse_files.fetch(url, timeout=10)
        except NoFile:
            self._remember_no_file(d, "404")
            return None
        except FetchFailed as exc:
            # Network problem: not a holiday. Nothing is recorded, so the next run retries.
            logger.warning("NSE index source fetch failed for %s: %s", d, exc)
            return None

        try:
            df = pd.read_csv(io.StringIO(nse_files.decode_csv_bytes(raw)))
        except (pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
            # A broken file is an error to report, not proof of a holiday.
            raise BadFile(f"Benchmark file for {d} cannot be parsed: {exc}") from exc
        df.columns = df.columns.str.strip()

        # Date validation: compare file's own trade date with requested date d
        date_col = next(
            (c for c in df.columns if c.lower() in ("index date", "index_date", "date")),
            None,
        )
        file_date: date | None = None
        raw_date: object = None
        if date_col is not None:
            non_null_dates = df[date_col].dropna()
            if not non_null_dates.empty:
                raw_date = non_null_dates.iloc[0]
                file_date = parse_nse_date(raw_date, dayfirst=True)

        if date_col is None or not _file_date_matches(raw_date, file_date, d):
            raw_val = df[date_col].iloc[0] if (date_col and not df[date_col].empty) else None
            logger.warning(
                "Benchmark trade date mismatch for %s: file reports %r (parsed: %s)",
                d,
                raw_val,
                file_date,
            )
            self._remember_no_file(d, "date mismatch")
            return None

        results: dict[str, float] = {}
        for row in df.to_dict("records"):
            idx_name = str(row.get("Index Name", "")).strip().lower()
            matched_code = INDEX_NAME_NORMALIZATION.get(idx_name)
            if matched_code:
                try:
                    val = float(str(row.get("Closing Index Value", "")).replace(",", "").strip())
                    results[matched_code] = val
                except (ValueError, TypeError):
                    pass

        if results:
            cache_df = pd.DataFrame(
                [{"index_code": k, "close": v, "date": d} for k, v in results.items()]
            )
            cache_df.to_parquet(cache_file, index=False)
            return results

        # File returned but no matching indices
        self._remember_no_file(d, "no matching indices")
        return None


def load_benchmarks(
    dates: Sequence[date],
    source: NSEIndexSource | None = None,
    delay: float | None = None,
    session: Session | None = None,
    refetch: bool = False,
) -> int:
    """Download and store benchmark index prices for the given dates.

    ``delay`` is the pause after each day (default: settings.BENCHMARK_DOWNLOAD_PAUSE_SECONDS).
    ``refetch`` downloads every day again instead of reading the day cache.
    """
    if delay is None:
        delay = settings.BENCHMARK_DOWNLOAD_PAUSE_SECONDS
    src = source or NSEIndexSource()
    total_saved = 0

    for d in dates:
        try:
            prices = src.fetch_prices(d, refetch=True) if refetch else src.fetch_prices(d)
        except (FetchFailed, BadFile) as exc:
            # One bad day must not stop the others; it stays missing and is retried next run.
            logger.warning("Benchmark fetch failed for %s: %s", d, exc)
            continue
        if not prices:
            continue

        records = [
            {
                "index_code": idx_code,
                "date": d,
                "close": close_val,
                "source": "NSE",
            }
            for idx_code, close_val in prices.items()
        ]

        if not records:
            continue

        with use_session(session) as s:
            upsert_rows(
                session=s,
                model=BenchmarkPrice,
                rows=records,
                update_columns=["close", "source"],
                index_elements=["index_code", "date"],
            )

        total_saved += len(records)
        if delay > 0:
            time.sleep(delay)

    return total_saved


def missing_benchmark_dates(session: Session, index_code: str = NIFTY_500) -> list[date]:
    """Price dates that have no benchmark row yet, minus dates known to be non-trading.

    Why: asking for "dates after the last stored one" never retries a day that was
    missed in the middle. Asking for every gap heals them.
    """
    price_dates = set(get_trading_dates(session))
    have = set(
        session.scalars(
            select(BenchmarkPrice.date).where(BenchmarkPrice.index_code == index_code)
        ).all()
    )
    known_non_trading = load_non_trading_days(BENCHMARK)
    return sorted(d for d in price_dates - have if d not in known_non_trading)


def load_benchmark_range(
    start: date,
    end: date,
    session: Session | None = None,
    refetch: bool = False,
) -> int:
    """Download benchmark closes for every calendar day in [start, end].

    Every day is probed, not just weekdays, because NSE holds weekend and holiday special
    sessions (Diwali Muhurat, Budget Saturdays). Days NSE has no index file for are
    remembered in the non-trading-days cache and skipped next time.
    """
    all_days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    known_non_trading = load_non_trading_days(BENCHMARK)
    dates = [d for d in all_days if d not in known_non_trading]
    logger.info("Loading benchmark history for %d dates (%s -> %s)", len(dates), start, end)
    return load_benchmarks(dates, session=session, refetch=refetch)
