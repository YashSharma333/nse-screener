"""Data access layer for the Streamlit UI (READ ONLY).

The UI only reads the Parquet cache through ``src/computation/cache_reader.py`` and the scan
engine (``src/conditions/scan.py``). It never opens MySQL, never downloads anything and never
rebuilds the cache: ``python run_pipeline.py --update`` (or ``--refresh-cache``) does that.

Memory (1 GB server): nothing here reads the whole cache at once. A scan streams the cache one
batch of whole stocks at a time and keeps only the matches; the stock detail reads one stock.
Results are remembered by Streamlit and forgotten as soon as the cache file changes (the token
below), so they never expire on a timer and the same work never runs again for nothing.

A scan on the page has a time limit (``settings.SCAN_TIME_LIMIT_SECONDS``, never below
``SCAN_TIME_LIMIT_MIN_SECONDS``). A stopped scan raises ``ScanTimeLimitError`` out of the
remembered function, so Streamlit never remembers it and the page shows why it stopped.
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st
from pydantic import ValidationError

from config import settings
from src.computation import cache_reader
from src.computation.indicators.resolver import IndicatorSpec, ind
from src.conditions import ConditionError, Node, condition_to_dict, parse_condition
from src.conditions.scan import ScanResult, ScanTimeLimitError, explain, scan, value_parts
from src.strategies.spec import StrategySpec

logger = logging.getLogger(__name__)

# One scan at a time: two people (or two tabs) scanning at once would double the memory.
_SCAN_LOCK = threading.Lock()

# The extra column every scan shows: today's % change.
CHANGE_1D = "% 1D"
_CHANGE_1D_PART = parse_condition(
    {"type": "indicator", "name": "percent_change", "params": {"length": 1}}
)

# The latest values the stock detail shows; all of them are saved in the cache.
SMA_50 = ind("sma", length=50)
SMA_200 = ind("sma", length=200)
EMA_20 = ind("ema", length=20)
RSI_14 = ind("rsi", length=14)
HIGH_252 = ind("window", source="high", length=252, stat="max", days_ago=1)
LOW_252 = ind("window", source="low", length=252, stat="min", days_ago=1)
VOLUME_AVERAGE_20 = ind("sma", source="volume", length=20)
DETAIL_INDICATORS = (SMA_50, SMA_200, EMA_20, RSI_14, HIGH_252, LOW_252, VOLUME_AVERAGE_20)


def get_cache_invalidation_token() -> tuple[float, str]:
    """Compute a lightweight cache invalidation token: (parquet_mtime, meta_sha256)."""
    cache_path = settings.INDICATORS_CACHE_PATH
    meta_path = cache_path.with_suffix(".meta.json")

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

    return mtime, meta_hash


def get_data_date() -> str | None:
    """The trading day of the cache (from the small meta file only), or None without a cache."""
    if not settings.INDICATORS_CACHE_PATH.exists():
        return None
    return cache_reader.read_data_date()


def saved_scans() -> dict[str, Node]:
    """Saved conditions to pick from: the entry condition of every strategy in the library."""
    scans: dict[str, Node] = {}
    folder = Path(settings.STRATEGY_LIBRARY_DIR)
    for path in sorted(folder.glob("*.json")) if folder.exists() else []:
        try:
            spec = StrategySpec.from_json(path)
        except (OSError, ValueError, ValidationError) as exc:
            logger.warning("Skipping strategy file %s: %s", path, exc)
            continue
        scans[spec.name] = spec.entry.condition
    return scans


def scan_time_limit() -> float:
    """The page's time limit per scan in seconds, read from settings when a scan runs."""
    limit = float(settings.SCAN_TIME_LIMIT_SECONDS)
    if limit < settings.SCAN_TIME_LIMIT_MIN_SECONDS:
        logger.warning(
            "SCAN_TIME_LIMIT_SECONDS=%g is below the minimum; using %g s",
            limit,
            settings.SCAN_TIME_LIMIT_MIN_SECONDS,
        )
        return float(settings.SCAN_TIME_LIMIT_MIN_SECONDS)
    return limit


def condition_key(condition: Node) -> str:
    """The condition as sorted JSON text: the same tree always gives the same cache key."""
    return json.dumps(condition_to_dict(condition), sort_keys=True)


@st.cache_data(max_entries=settings.SCAN_CACHE_ENTRIES, show_spinner=False)
def _scan_cached(condition_json: str, cache_token: tuple[float, str]) -> dict[str, Any]:
    """Scan the newest day with one condition; remembered until the cache file changes.

    A scan that runs past the time limit raises ``ScanTimeLimitError``: Streamlit does not
    remember a call that raised, so a stopped scan is never cached."""
    del cache_token  # only part of the key: a new cache file means a new answer
    condition = parse_condition(json.loads(condition_json))
    day = cache_reader.latest_day()
    if day is None:
        return {"rows": pd.DataFrame(), "stocks": 0, "seconds": 0.0, "day": None, "values": []}
    values = {CHANGE_1D: _CHANGE_1D_PART}
    values.update(value_parts(condition, limit=settings.SCAN_VALUE_COLUMNS_MAX))
    limit = scan_time_limit()
    with _SCAN_LOCK:
        try:
            result: ScanResult = scan(
                condition, on_day=day, values=values, time_limit_seconds=limit
            )
        except ScanTimeLimitError as exc:
            logger.warning(
                "Scan stopped at the time limit: %.1f s, %d stocks checked, condition %s",
                exc.seconds,
                exc.stocks_scanned,
                condition_json,
            )
            raise
    logger.info(
        "Scan: %d matches of %d stocks in %.1f s",
        len(result.rows),
        result.stocks_scanned,
        result.seconds,
    )
    return {
        "rows": result.rows,
        "stocks": result.stocks_scanned,
        "seconds": result.seconds,
        "day": day,
        "values": result.value_columns,
    }


def run_scan(condition: Node) -> dict[str, Any]:
    """Matches of ``condition`` on the newest day: ``rows``, ``stocks``, ``seconds``, ``day``,
    ``values`` (the names of the value columns in ``rows``). Raises ``ScanTimeLimitError``
    when the scan ran past the time limit (nothing is remembered then)."""
    return _scan_cached(condition_key(condition), get_cache_invalidation_token())


@st.cache_data(max_entries=32, show_spinner=False)
def _stock_history_cached(symbol: str, cache_token: tuple[float, str]) -> pd.DataFrame:
    """One stock's cached history (prices plus the detail indicators); reads one row group."""
    del cache_token
    return cache_reader.load_with_indicators(DETAIL_INDICATORS, symbols=[symbol])


def get_stock_history(symbol: str) -> pd.DataFrame:
    """History of one stock with the detail indicators, oldest day first."""
    return _stock_history_cached(symbol, get_cache_invalidation_token())


def explain_match(condition: Node, history: pd.DataFrame) -> list[dict[str, Any]]:
    """Each top-level part of ``condition`` on the stock's newest day: text, passed, values."""
    try:
        return explain(condition, history)
    except ConditionError as exc:
        logger.warning("Could not explain the match: %s", exc)
        return []


@st.cache_data(ttl=None, max_entries=8, show_spinner=False)
def _symbol_indicators_cached(
    symbol: str, specs: tuple[IndicatorSpec, ...], cache_token: tuple[float, str]
) -> pd.DataFrame:
    """One symbol's history with the indicator columns asked for, remembered by Streamlit."""
    del cache_token
    return cache_reader.load_with_indicators(specs, symbols=[symbol])


def get_symbol_indicators(symbol: str, specs: tuple[IndicatorSpec, ...]) -> pd.DataFrame:
    """History of one symbol plus the given indicators (used by the stock inspector)."""
    return _symbol_indicators_cached(symbol, tuple(specs), get_cache_invalidation_token())


def render_uninitialized_prompt() -> None:
    """Tell the user there is no data and how to create it (the UI itself never loads data)."""
    st.info(
        "No data yet. Run `scripts/run_app.sh` or `python run_pipeline.py --update`. "
        "First time? See the README section 'Building the database from scratch'."
    )
