"""Tests for statistical pair-trading analytics (Phase 7C)."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from config import settings
from src.pairs import compute_pair_stats, pair_band_series, scan_pairs


def _write_cache(frames: list[pd.DataFrame]) -> None:
    df = pd.concat(frames, ignore_index=True)
    df = df.sort_values(["symbol", "date"]).reset_index(drop=True)
    table = pa.Table.from_pandas(df, preserve_index=False)
    # Ensure Arrow date32 type for date column (repo convention S5).
    date_idx = table.schema.get_field_index("date")
    table = table.set_column(
        date_idx,
        pa.field("date", pa.date32()),
        table.column(date_idx).cast(pa.date32()),
    )
    settings.INDICATORS_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, settings.INDICATORS_CACHE_PATH)


def test_compute_pair_stats_exact_formulas_and_mean_reversion() -> None:
    rng = np.random.default_rng(42)
    n = 120
    # Base random walk B, cointegrated A = 2.0 * B + mean-reverting spread
    b = 100.0 + np.cumsum(rng.normal(0.0, 1.0, size=n))
    spread = np.zeros(n)
    for t in range(1, n):
        spread[t] = 0.6 * spread[t - 1] + rng.normal(0.0, 0.5)
    spread[-1] = 3.0  # widen spread on final day for a clear positive Z-score
    a = 2.0 * b + spread

    result = compute_pair_stats("AAA", "BBB", a, b, min_obs=60)
    assert result is not None
    assert result.observations == n
    ratio = a / b
    expected_mean = float(np.mean(ratio))
    expected_sd = float(np.std(ratio, ddof=1))
    assert result.ratio == pytest.approx(round(float(ratio[-1]), 4))
    assert result.mean == pytest.approx(round(expected_mean, 4))
    assert result.sd == pytest.approx(round(expected_sd, 4))
    assert result.z_score == pytest.approx(
        round((float(ratio[-1]) - expected_mean) / expected_sd, 4)
    )
    assert result.z_score > 1.5
    assert result.return_correlation > 0.8
    assert result.hedge_ratio == pytest.approx(2.0, abs=0.15)
    assert result.half_life is not None and result.half_life > 0
    assert result.adf_score is not None and result.adf_score < 0


def test_pair_band_series_aligns_dates_and_2sd_bands() -> None:
    dates = [date(2026, 1, 1) + timedelta(days=i) for i in range(10)]
    a = np.linspace(100.0, 110.0, 10)
    b = np.full(10, 50.0)
    points = pair_band_series(dates, a, b)
    assert len(points) == 10
    assert points[0].date == "2026-01-01"
    assert points[0].upper_2sd > points[0].mean > points[0].lower_2sd


def test_scan_pairs_has_no_lookahead_and_filters_to_eq() -> None:
    rng = np.random.default_rng(7)
    n = 80
    days = [date(2025, 1, 1) + timedelta(days=i) for i in range(n)]
    b = 100.0 + np.cumsum(rng.normal(0.0, 1.0, size=n))
    a = 1.5 * b + rng.normal(0.0, 0.3, size=n)
    c = 100.0 + np.cumsum(rng.normal(0.0, 2.0, size=n))

    def frame(sym: str, prices: np.ndarray, series: str, mcap: float) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "symbol": sym,
                "date": days,
                "series": series,
                "close": prices,
                "volume": 10000.0,
                "market_cap": mcap,
            }
        )

    _write_cache(
        [
            frame("AAA", a, "EQ", 5e11),
            frame("BBB", b, "EQ", 4e11),
            frame("ILLIQ", c, "BE", 9e11),  # non-EQ must be excluded
        ]
    )
    cutoff = days[59]
    first = scan_pairs(
        lookback_days=60,
        universe_size=10,
        min_abs_z=0.0,
        min_correlation=-1.0,
        as_of=cutoff,
        symbol_a="AAA",
        symbol_b="BBB",
    )
    assert first.universe_size == 2
    assert len(first.pairs) == 1
    assert first.pairs[0].symbol_a == "AAA"
    assert first.pairs[0].symbol_b == "BBB"
    assert first.band_series is not None and len(first.band_series) == 60

    # Mutate prices strictly after cutoff: result as_of cutoff must be identical.
    a_mut = a.copy()
    a_mut[60:] = 9999.0
    _write_cache(
        [
            frame("AAA", a_mut, "EQ", 5e11),
            frame("BBB", b, "EQ", 4e11),
            frame("ILLIQ", c, "BE", 9e11),
        ]
    )
    second = scan_pairs(
        lookback_days=60,
        universe_size=10,
        min_abs_z=0.0,
        min_correlation=-1.0,
        as_of=cutoff,
        symbol_a="AAA",
        symbol_b="BBB",
    )
    assert second.pairs == first.pairs
