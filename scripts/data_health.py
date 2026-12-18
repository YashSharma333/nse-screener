"""
Data health report: read-only checks that prove the stored data is sound.

    python run_pipeline.py --data-health        (or: python -m scripts.data_health)

Every check runs SELECT queries only and never changes a row. Each one ends as PASS, WARN
(worth a look, but allowed: a suspended stock, a market cap NSE never published), FAIL (the
data is wrong) or INFO (context). The result goes to the screen and to
reports/data_health.csv. Exit code 1 means at least one FAIL.

Checks that already exist elsewhere are not repeated here, only counted under "known_items":
ex-day continuity (reports/adj_continuity.csv), the 20% gap flags (jump_flags table) and the
NSE 52-week cross-check (scripts/crosscheck_52w.py).
"""

from __future__ import annotations

import bisect
import json
import logging
import random
import sys
from dataclasses import dataclass
from datetime import date
from typing import Any

import numpy as np
import pandas as pd
import pyarrow.parquet as pq
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from config import settings
from src.common.db import use_session
from src.common.trading_calendar import get_trading_dates, is_recent_date
from src.db.data_service import compute_market_indicators, get_db_cache_metadata
from src.db.models import DailyPrice
from src.etl.adjusted_prices import adjusted_prices
from src.etl.continuity import continuity_by_series
from src.ingestion.benchmark import INDEX_NAME_NORMALIZATION, missing_benchmark_dates
from src.ingestion.mcap_loader import read_cached_mcap
from src.ingestion.price_loader import find_price_gaps
from src.ingestion.renames import family, join_renamed_stocks, load_chains_from_db

logger = logging.getLogger(__name__)

PRICE_COLUMNS = ["open", "high", "low", "close"]
# Text that a pandas or Python "missing" value turns into when it is written as a string.
MISSING_TEXT = ("nan", "none", "null", "")
# Cached prices are rounded to 4 decimals, so a real difference is bigger than this.
PRICE_TOLERANCE = 0.0005


@dataclass
class CheckResult:
    """One check: ``count`` is the number of bad items, ``sample`` a few of them."""

    name: str
    status: str  # PASS, WARN, FAIL or INFO
    count: int
    detail: str
    sample: pd.DataFrame | None = None


# --- small helpers ---------------------------------------------------------------------------


def _read(session: Session, sql: str, **params: Any) -> pd.DataFrame:
    """Run one SELECT and return it as a table (dates as ``date``, numbers as floats)."""
    frame = pd.read_sql(text(sql), session.connection(), params=params or None)
    for column in frame.columns:
        if column in {"date", "first_day", "last_day", "last_price"}:
            frame[column] = pd.to_datetime(frame[column]).dt.date
        elif frame[column].dtype == object and column not in {"symbol", "series", "isin"}:
            converted = pd.to_numeric(frame[column], errors="coerce")
            if converted.notna().sum() == frame[column].notna().sum():
                frame[column] = converted  # MySQL returns Decimal objects
    return frame


def _scalar(session: Session, sql: str, **params: Any) -> Any:
    return session.execute(text(sql), params).scalar()


def _verdict(name: str, bad: int, detail: str, sample: pd.DataFrame | None, level: str = "FAIL"):
    """PASS when nothing is bad, otherwise ``level`` (FAIL or WARN)."""
    status = "PASS" if bad == 0 else level
    shown = (
        None if sample is None or sample.empty else sample.head(settings.DATA_HEALTH_SAMPLE_ROWS)
    )
    return CheckResult(name, status, int(bad), detail, shown)


def _recent_cutoff(session: Session) -> date | None:
    """The oldest of the last N trading dates: a price on or after it counts as recent."""
    days = get_trading_dates(session)
    if not days:
        return None
    return days[-min(settings.SECURITY_ACTIVE_TRADING_DAYS, len(days))]


# --- raw price checks ------------------------------------------------------------------------


def check_duplicate_rows(session: Session) -> CheckResult:
    """No (symbol, date) may be stored twice; the unique key should make this impossible."""
    dupes = _read(
        session,
        "SELECT symbol, date, COUNT(*) AS n FROM daily_prices "
        "GROUP BY symbol, date HAVING COUNT(*) > 1",
    )
    return _verdict("duplicate_rows", len(dupes), f"{len(dupes)} duplicated (symbol, date)", dupes)


OHLC_PROBLEM = (
    "close IS NULL OR high < low OR close > high OR close < low OR open > high OR open < low "
    "OR open <= 0 OR high <= 0 OR low <= 0 OR close <= 0"
)


def check_ohlc(session: Session) -> CheckResult:
    """Prices must be positive, high >= low, and open and close inside the day's range."""
    bad = _scalar(session, f"SELECT COUNT(*) FROM daily_prices WHERE {OHLC_PROBLEM}")
    sample = _read(
        session,
        f"SELECT symbol, date, open, high, low, close FROM daily_prices WHERE {OHLC_PROBLEM} "
        "ORDER BY date DESC, symbol LIMIT :n",
        n=settings.DATA_HEALTH_SAMPLE_ROWS,
    )
    return _verdict("ohlc", bad, f"{bad} rows with impossible prices", sample)


def check_volume(session: Session) -> CheckResult:
    """Volume is never negative. Zero-volume rows are counted (allowed: no trades that day)."""
    negative = _scalar(session, "SELECT COUNT(*) FROM daily_prices WHERE volume < 0")
    zero = _scalar(session, "SELECT COUNT(*) FROM daily_prices WHERE volume = 0")
    sample = _read(
        session,
        "SELECT symbol, date, volume FROM daily_prices WHERE volume < 0 "
        "ORDER BY date DESC, symbol LIMIT :n",
        n=settings.DATA_HEALTH_SAMPLE_ROWS,
    )
    detail = f"{negative} negative volumes; {zero} rows with zero volume (allowed)"
    return _verdict("volume", negative, detail, sample)


def check_rows_per_date(session: Session) -> CheckResult:
    """A date with far fewer rows than the dates before it was probably loaded only in part."""
    counts = _read(session, "SELECT date, COUNT(*) AS n FROM daily_prices GROUP BY date")
    counts = counts.sort_values("date").reset_index(drop=True)
    # Median of the PREVIOUS dates only (shift), so a bad day never lowers its own yardstick.
    counts["usual"] = (
        counts["n"].shift(1).rolling(settings.DATA_HEALTH_DAY_WINDOW, min_periods=1).median()
    )
    low = counts[counts["n"] < settings.DATA_HEALTH_MIN_DAY_SHARE * counts["usual"]]
    detail = f"{len(low)} dates below {settings.DATA_HEALTH_MIN_DAY_SHARE:.0%} of the usual count"
    return _verdict("rows_per_date", len(low), detail, low)


def check_benchmark_dates(session: Session) -> CheckResult:
    """Every price date from an index's first close on has a close, and no index date lacks prices.

    Why "from its first close on": NSE publishes some indices only from a later date (Total
    Market from 2021, the two 100-indices from 2018). Days before that are not gaps. An index
    with no closes at all has no first date, so every price day still counts as missing.
    """
    price_days = set(get_trading_dates(session))
    problems: list[dict[str, Any]] = []
    for index_code in sorted(set(INDEX_NAME_NORMALIZATION.values())):
        index_days = _read(
            session,
            "SELECT DISTINCT date FROM benchmark_prices WHERE index_code = :code",
            code=index_code,
        )
        first_close = min(index_days["date"]) if len(index_days) else None
        for day in missing_benchmark_dates(session, index_code):
            if first_close is None or day >= first_close:
                problems.append(
                    {"index_code": index_code, "date": day, "problem": "no index close"}
                )
        for day in sorted(set(index_days["date"]) - price_days):
            problems.append({"index_code": index_code, "date": day, "problem": "no prices"})
    table = pd.DataFrame(problems, columns=["index_code", "date", "problem"])
    per_index = table.groupby("index_code").size().to_dict() if problems else {}
    return _verdict(
        "benchmark_dates", len(table), f"mismatched dates per index: {per_index}", table
    )


def check_calendar_gaps(session: Session) -> CheckResult:
    """Calendar days inside the price history with no prices and no 'non-trading' record.

    Why recent days are only a WARN: a missing NSE file from the last few days is never saved
    as a holiday (NSE may publish late), so a weekend stays a gap until a later --update
    rechecks it. Only older gaps are unexplained and FAIL.
    """
    gaps = find_price_gaps(session)
    waiting = [day for day in gaps if is_recent_date(day)]
    unexplained = [day for day in gaps if not is_recent_date(day)]
    table = pd.DataFrame({"date": gaps, "waiting_for_recheck": [day in waiting for day in gaps]})
    if unexplained:
        detail = f"{len(unexplained)} unexplained missing days"
        if waiting:
            detail += f" (+{len(waiting)} recent, waiting for --update to recheck)"
        return _verdict("calendar_gaps", len(unexplained), detail, table)
    detail = f"{len(waiting)} recent days without prices, waiting for --update to recheck"
    return _verdict("calendar_gaps", len(waiting), detail, table, level="WARN")


def check_symbol_gaps(session: Session) -> CheckResult:
    """Trading dates missing inside one stock's own history (suspensions are normal: WARN)."""
    spans = _read(
        session,
        "SELECT symbol, MIN(date) AS first_day, MAX(date) AS last_day, COUNT(*) AS n "
        "FROM daily_prices GROUP BY symbol",
    )
    days = get_trading_dates(session)
    spans["expected"] = [
        bisect.bisect_right(days, last) - bisect.bisect_left(days, first)
        for first, last in zip(spans["first_day"], spans["last_day"], strict=True)
    ]
    spans["missing"] = spans["expected"] - spans["n"]
    gappy = spans[spans["missing"] > 0].sort_values("missing", ascending=False)
    detail = f"{len(gappy)} stocks miss {int(gappy['missing'].sum())} days inside their history"
    return _verdict("symbol_gaps", len(gappy), detail, gappy, level="WARN")


# --- indicator cache checks ------------------------------------------------------------------


def _cache_meta() -> dict[str, Any] | None:
    meta_path = settings.INDICATORS_CACHE_PATH.with_suffix(".meta.json")
    if not meta_path.exists() or not settings.INDICATORS_CACHE_PATH.exists():
        return None
    return json.loads(meta_path.read_text(encoding="utf-8"))


def check_cache_meta(session: Session) -> CheckResult:
    """The cache was built from the database as it is now (same dates, events, schema)."""
    meta = _cache_meta()
    if meta is None:
        return CheckResult("cache_meta", "FAIL", 1, "no indicator cache or meta file")
    now = get_db_cache_metadata(session.connection())
    differ = [
        {"field": key, "cache": meta.get(key), "database": value}
        for key, value in now.items()
        if meta.get(key) != value
    ]
    detail = "cache matches the database" if not differ else "cache is stale (run --refresh-cache)"
    return _verdict("cache_meta", len(differ), detail, pd.DataFrame(differ))


def _sample_symbols(session: Session) -> list[str]:
    """Seeded sample of cached stocks, half of them with an applied event when possible."""
    cached = set(
        pq.read_table(settings.INDICATORS_CACHE_PATH, columns=["symbol"])["symbol"].to_pylist()
    )
    with_events = sorted(
        cached & set(_read(session, "SELECT DISTINCT symbol FROM adj_factors")["symbol"])
    )
    rng = random.Random(settings.DATA_HEALTH_SEED)
    wanted = settings.DATA_HEALTH_SAMPLE_SYMBOLS
    chosen = rng.sample(with_events, min(wanted // 2, len(with_events)))
    others = sorted(cached - set(chosen))
    chosen += rng.sample(others, min(wanted - len(chosen), len(others)))
    return sorted(chosen)


def _cached_rows(symbols: list[str], columns: list[str] | None = None) -> pd.DataFrame:
    table = pq.read_table(
        settings.INDICATORS_CACHE_PATH, columns=columns, filters=[("symbol", "in", symbols)]
    ).to_pandas()
    table["date"] = pd.to_datetime(table["date"]).dt.date
    return table


def _prices_and_events(
    session: Session, symbols: list[str], start: date | None
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Raw rows and applied events of ``symbols`` (from ``start`` on), read through every former
    name and joined under the current one, exactly as the cache build reads them."""
    chains = load_chains_from_db(session)
    names = sorted(set().union(*(family(symbol, chains) for symbol in symbols)))
    query = select(DailyPrice.__table__).where(DailyPrice.symbol.in_(names))
    if start is not None:
        query = query.where(DailyPrice.date >= start)
    rows = pd.read_sql(query, session.connection())
    rows["date"] = pd.to_datetime(rows["date"]).dt.date
    for column in [*PRICE_COLUMNS, "prev_close", "volume", "market_cap"]:
        rows[column] = pd.to_numeric(rows[column], errors="coerce")
    events = _read(session, "SELECT symbol, date, factor FROM adj_factors")
    events = events[events["symbol"].isin(names)].reset_index(drop=True)
    return join_renamed_stocks(rows, events, chains)


def _later_events_product(days: pd.Series, events: pd.DataFrame) -> np.ndarray:
    """For each day, the product of the factors of events AFTER it (written out on purpose,
    independent of src/etl/adjusted_prices.py, so the check does not grade its own homework)."""
    factor = np.ones(len(days))
    for event in events.itertuples():
        factor[(days < event.date).to_numpy()] *= float(event.factor)
    return factor


def check_cache_prices(session: Session) -> CheckResult:
    """Cached prices equal raw prices times the later events' factors (sampled stocks)."""
    if _cache_meta() is None:
        return CheckResult("cache_prices", "FAIL", 1, "no indicator cache")
    symbols = _sample_symbols(session)
    cached = _cached_rows(symbols, ["symbol", "date", *PRICE_COLUMNS])
    first_cached = cached["date"].min() if len(cached) else None
    raw, events = _prices_and_events(session, symbols, first_cached)
    expected = []
    for symbol, rows in raw.groupby("symbol"):
        rows = rows.copy()
        factor = _later_events_product(rows["date"], events[events["symbol"] == symbol])
        for column in PRICE_COLUMNS:
            rows[column] = np.round(rows[column].astype(float) * factor, 4)
        expected.append(rows[["symbol", "date", *PRICE_COLUMNS]])
    want = pd.concat(expected, ignore_index=True) if expected else pd.DataFrame()
    both = cached.merge(want, on=["symbol", "date"], how="left", suffixes=("_cache", "_db"))
    wrong = np.zeros(len(both), dtype=bool)
    for column in PRICE_COLUMNS:
        cache_value, db_value = both[f"{column}_cache"], both[f"{column}_db"]
        differs = (cache_value - db_value).abs() > PRICE_TOLERANCE
        wrong |= (differs | (db_value.isna() & cache_value.notna())).to_numpy()
    bad = both[wrong][["symbol", "date", "close_cache", "close_db"]]
    detail = f"{len(bad)} of {len(both)} cached price rows differ ({len(symbols)} stocks sampled)"
    return _verdict("cache_prices", len(bad), detail, bad)


def check_cache_indicators(session: Session) -> CheckResult:
    """Indicators recomputed from the database (same warm-up) equal the cached ones."""
    meta = _cache_meta()
    if meta is None:
        return CheckResult("cache_indicators", "FAIL", 1, "no indicator cache")
    symbols = _sample_symbols(session)
    window_start = meta.get("history_window_start")
    start = None
    if window_start:
        # The cache build reads warm-up bars before the window; read the same ones.
        days = get_trading_dates(session)
        cut = bisect.bisect_left(days, date.fromisoformat(window_start))
        # Older meta files lack warmup_bars: use the same number the cache build asks for.
        default_warmup = max(settings.INDICATOR_WARMUP_BARS, settings.INDICATOR_MIN_WARMUP_BARS)
        warmup = meta.get("warmup_bars")
        start = days[max(0, cut - int(default_warmup if warmup is None else warmup))]
    raw, events = _prices_and_events(session, symbols, start)
    fresh = compute_market_indicators(adjusted_prices(raw, events))
    cached = _cached_rows(symbols)
    columns = [spec.column for spec in settings.PRECOMPUTED_INDICATORS]
    both = cached.merge(fresh, on=["symbol", "date"], suffixes=("_cache", "_fresh"))
    wrong = np.zeros(len(both), dtype=bool)
    for column in columns:
        cache_value = both[f"{column}_cache"].astype(float).to_numpy()
        fresh_value = both[f"{column}_fresh"].astype(float).to_numpy()
        wrong |= ~np.isclose(cache_value, fresh_value, rtol=1e-9, atol=1e-6, equal_nan=True)
    bad = both[wrong][["symbol", "date"]]
    detail = f"{len(bad)} of {len(both)} cached rows differ in {len(columns)} indicator columns"
    return _verdict("cache_indicators", len(bad), detail, bad)


# --- reference data checks -------------------------------------------------------------------


def check_market_cap(session: Session) -> CheckResult:
    """EQ rows from the first market-cap date: NULL is allowed (WARN) unless NSE's PR bundle
    had a value for that stock and day (FAIL: the loader missed it)."""
    nulls = _read(
        session,
        "SELECT symbol, date FROM daily_prices "
        "WHERE series = 'EQ' AND date >= :first AND market_cap IS NULL",
        first=settings.FIRST_MCAP_DATE,
    )
    missed: list[pd.DataFrame] = []
    for day, rows in nulls.groupby("date"):
        bundle = read_cached_mcap(day)
        if bundle is None:
            continue
        in_bundle = bundle[bundle["series"] == "EQ"]["symbol"]
        missed.append(rows[rows["symbol"].isin(in_bundle)])
    lost = pd.concat(missed, ignore_index=True) if missed else pd.DataFrame(columns=nulls.columns)
    by_month = nulls.groupby(pd.to_datetime(nulls["date"]).dt.strftime("%Y-%m")).size().to_dict()
    detail = (
        f"{len(nulls)} EQ rows without market cap (by month: {by_month}); "
        f"{len(lost)} of them have a value in NSE's cached PR bundle"
    )
    if len(lost):
        return _verdict("market_cap", len(lost), detail, lost)
    return _verdict("market_cap", len(nulls), detail, nulls, level="WARN")


def check_stale_securities(session: Session) -> CheckResult:
    """A security marked 'active' must have traded in the last N trading dates."""
    cutoff = _recent_cutoff(session)
    last = _read(
        session,
        "SELECT s.symbol, s.status, MAX(p.date) AS last_price FROM securities s "
        "JOIN daily_prices p ON p.symbol = s.symbol WHERE s.status = 'active' "
        "GROUP BY s.symbol, s.status",
    )
    stale = (
        last[last["last_price"] < cutoff].sort_values("last_price") if cutoff else last.iloc[0:0]
    )
    detail = f"{len(stale)} 'active' securities with no price since {cutoff}"
    return _verdict("stale_securities", len(stale), detail, stale)


def check_orphan_prices(session: Session) -> CheckResult:
    """Prices of a symbol missing from securities: FAIL if it traded on the latest date, else
    WARN (a delisted or renamed name, or an expired rights ticker, that NSE's listing files no
    longer have)."""
    days = get_trading_dates(session)
    orphans = _read(
        session,
        "SELECT p.symbol, MAX(p.date) AS last_price, COUNT(*) AS n FROM daily_prices p "
        "LEFT JOIN securities s ON s.symbol = p.symbol WHERE s.symbol IS NULL GROUP BY p.symbol",
    )
    today = orphans[orphans["last_price"] == days[-1]] if days else orphans.iloc[0:0]
    detail = (
        f"{len(orphans)} symbols with prices but no security row; "
        f"{len(today)} of them traded on the latest date"
    )
    if len(today):
        return _verdict("orphan_prices", len(today), detail, today)
    recent_first = orphans.sort_values("last_price", ascending=False)
    return _verdict("orphan_prices", len(orphans), detail, recent_first, level="WARN")


def check_isin_text(session: Session) -> CheckResult:
    """An ISIN must never be the text 'nan' / 'None' / '' (a missing value written as text)."""
    placeholders = ", ".join(f"'{word}'" for word in MISSING_TEXT)
    frames = []
    for table in ("daily_prices", "securities", "corporate_actions"):
        found = _read(
            session,
            f"SELECT symbol, isin FROM {table} WHERE LOWER(isin) IN ({placeholders})",
        )
        frames.append(found.assign(table=table))
    bad = pd.concat(frames, ignore_index=True)
    per_table = bad.groupby("table").size().to_dict() if len(bad) else {}
    return _verdict("isin_text", len(bad), f"ISINs stored as text placeholders: {per_table}", bad)


def check_adj_continuity(session: Session) -> CheckResult:
    """Ex-day continuity of the applied adjustment events, per series.

    After an event's factor is applied, the adjusted price must be about flat across the ex-day.
    WARN (never FAIL: each odd event is already listed in reports/adj_continuity.csv) when a
    series with enough events falls below ``DATA_HEALTH_CONTINUITY_MIN_PASS_PCT``.
    """
    table = continuity_by_series(session)
    detail = "; ".join(
        f"{r.series} {r.events} events, {r.flagged} flagged ({r.pass_pct}% pass)"
        for r in table.itertuples()
    )
    judged = table[table["events"] >= settings.DATA_HEALTH_CONTINUITY_MIN_EVENTS]
    weak = judged[judged["pass_pct"] < settings.DATA_HEALTH_CONTINUITY_MIN_PASS_PCT]
    return _verdict("adj_continuity", len(weak), detail or "no applied events", weak, level="WARN")


def known_items(session: Session) -> CheckResult:
    """Counts from the checks that live elsewhere, shown as context (never a FAIL)."""
    flags = _read(session, "SELECT status, COUNT(*) AS n FROM jump_flags GROUP BY status")
    funds = _scalar(session, "SELECT COUNT(*) FROM daily_prices WHERE isin LIKE 'INF%'")
    continuity = settings.REPORTS_DIR / "adj_continuity.csv"
    odd_events = len(pd.read_csv(continuity)) if continuity.exists() else "not written yet"
    detail = (
        f"gap flags by status {dict(zip(flags['status'], flags['n'], strict=True))}; "
        f"fund (INF...) price rows {funds}; reports/adj_continuity.csv rows {odd_events}; "
        "52-week cross-check: python run_pipeline.py --crosscheck-52w"
    )
    return CheckResult("known_items", "INFO", 0, detail)


CHECKS = [
    check_duplicate_rows,
    check_ohlc,
    check_volume,
    check_rows_per_date,
    check_benchmark_dates,
    check_calendar_gaps,
    check_symbol_gaps,
    check_cache_meta,
    check_cache_prices,
    check_cache_indicators,
    check_market_cap,
    check_stale_securities,
    check_orphan_prices,
    check_isin_text,
    check_adj_continuity,
    known_items,
]


# --- running and reporting -------------------------------------------------------------------


def run_checks(session: Session) -> list[CheckResult]:
    """Run every check in order. Read-only: SELECT queries only, the session is never changed."""
    results = []
    for check in CHECKS:
        logger.info("Data health: %s", check.__name__)
        results.append(check(session))
    return results


def print_report(results: list[CheckResult]) -> None:
    """One line per check, then the sample rows of every check that is not PASS."""
    print("\nDATA HEALTH")
    for r in results:
        print(f"  {r.status:<4}  {r.name:<18} {r.detail}")
    for r in results:
        if r.status in ("FAIL", "WARN") and r.sample is not None:
            print(f"\n{r.status} {r.name}: first rows\n{r.sample.to_string(index=False)}")
    failed = [r.name for r in results if r.status == "FAIL"]
    print(f"\nResult: {'FAIL ' + ', '.join(failed) if failed else 'PASS'}")


def write_report(results: list[CheckResult]) -> None:
    path = settings.REPORTS_DIR / "data_health.csv"
    path.parent.mkdir(parents=True, exist_ok=True)
    rows = [
        {"check": r.name, "status": r.status, "count": r.count, "detail": r.detail} for r in results
    ]
    pd.DataFrame(rows).to_csv(path, index=False)


def main(session: Session | None = None) -> int:
    """Run, print, write reports/data_health.csv; return 1 if any check FAILed, else 0."""
    with use_session(session) as s:
        results = run_checks(s)
    print_report(results)
    write_report(results)
    return 1 if any(r.status == "FAIL" for r in results) else 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(main())
