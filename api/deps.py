"""Shared helpers of the API. Read-only: only the Parquet cache and its small meta file."""

from __future__ import annotations

import datetime as dt

from config import settings
from src.computation import cache_reader
from src.computation.cache_reader import cache_token

__all__ = ["NoDataError", "cache_reader", "cache_token", "data_date", "is_stale", "today"]

NO_DATA_MESSAGE = "No data yet: the nightly update has not built the cache."


class NoDataError(Exception):
    """The nightly update has not built the cache yet; the API answers 503."""


def today() -> dt.date:
    """Today's date. A function of its own so tests can pin it."""
    return dt.date.today()


def data_date() -> str | None:
    """The trading day of the cache from the meta file only, or None without a cache."""
    if not settings.INDICATORS_CACHE_PATH.exists():
        return None
    value = cache_reader.read_data_date()
    return value if isinstance(value, str) else None  # a damaged meta file must not break health


def is_stale(date_text: str | None) -> bool:
    """True when the data is more than ``API_STALE_DAYS`` calendar days old.

    No data, or a date that cannot be read, also counts as stale: nothing fresh to show.
    """
    if not date_text:
        return True
    try:
        age = (today() - dt.date.fromisoformat(date_text)).days
    except (TypeError, ValueError):
        return True
    return age > settings.API_STALE_DAYS
