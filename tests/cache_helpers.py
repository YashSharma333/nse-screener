"""Write a small indicator cache (Parquet plus its meta file) for tests that READ the cache.

The real cache is built only by ``src.db.data_service`` (in batches, from the database). Tests of
readers, the UI and the guards just need a file in the right shape, so this writes one directly,
with the same meta fields the build writes.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd

from config import settings
from src.db.data_service import _write_meta


def write_cache(
    df: pd.DataFrame, cache_path: Path | None = None, meta_dict: dict[str, Any] | None = None
) -> None:
    """Save ``df`` (sorted by symbol and date) as the cache at ``cache_path`` with its meta."""
    cache_path = cache_path or settings.INDICATORS_CACHE_PATH
    if df.empty:
        return
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    if {"symbol", "date"} <= set(df.columns):
        df = df.sort_values(["symbol", "date"]).reset_index(drop=True)
    df.to_parquet(cache_path, index=False, engine="pyarrow")
    _write_meta(cache_path.with_suffix(".meta.json"), meta_dict or {}, len(df))
