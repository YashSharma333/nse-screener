"""Vectorized pair-trading analytics over the liquid EQ universe (Phase 7C).

Streams ``indicators.parquet`` via ``cache_reader.iter_stock_batches`` and caps the universe to
the top ``PAIR_UNIVERSE_MAX`` (200) liquid ``EQ`` stocks by market cap and 20-day average turnover
so peak memory stays safe on a 1 GB RAM VM. All statistics are computed with NumPy/Pandas only
(no SciPy/Statsmodels dependency).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date
from typing import Any

import numpy as np
import pandas as pd

from config import settings
from src.computation.cache_reader import iter_stock_batches


@dataclass(frozen=True)
class PairResult:
    """Summary statistics for one aligned stock pair ``(symbol_a, symbol_b)``."""

    symbol_a: str
    symbol_b: str
    observations: int
    ratio: float
    mean: float
    sd: float
    z_score: float
    return_correlation: float
    hedge_ratio: float
    half_life: float | None
    adf_score: float | None


@dataclass(frozen=True)
class PairBandPoint:
    """One day in a pair's ratio / Z-score band series."""

    date: str
    ratio: float
    mean: float
    upper_2sd: float
    lower_2sd: float
    z_score: float


@dataclass(frozen=True)
class PairScanResult:
    """Result of scanning the liquid EQ universe for statistical pairs."""

    as_of: str | None
    universe_size: int
    pairs: list[PairResult]
    band_series: list[PairBandPoint] | None = None


def _ols_slope_intercept(x: np.ndarray, y: np.ndarray) -> tuple[float, float] | None:
    """Ordinary least squares slope ``beta`` and intercept ``alpha`` for ``y = alpha + beta*x``."""
    x_mean = float(np.mean(x))
    y_mean = float(np.mean(y))
    dx = x - x_mean
    denom = float(np.dot(dx, dx))
    if denom <= 0.0:
        return None
    beta = float(np.dot(dx, y - y_mean) / denom)
    alpha = y_mean - beta * x_mean
    return beta, alpha


def _ou_half_life_and_adf(spread: np.ndarray) -> tuple[float | None, float | None]:
    """Estimate Ornstein-Uhlenbeck half-life and DF/ADF(0) t-statistic on ``spread``.

    Regresses ``delta_s[t] = c + lam * s[t-1] + eps[t]`` via OLS.
    - ``half_life = -ln(2) / lam`` when ``lam < 0`` (mean-reverting), else ``None``.
    - ``adf_score = lam / SE(lam)`` (more negative = stronger mean-reversion evidence).
    """
    if len(spread) < 10:
        return None, None
    lag = spread[:-1]
    diff = np.diff(spread)
    fit = _ols_slope_intercept(lag, diff)
    if fit is None:
        return None, None
    lam, intercept = fit
    residuals = diff - (intercept + lam * lag)
    dof = len(diff) - 2
    if dof <= 0:
        return None, None
    s2 = float(np.dot(residuals, residuals)) / dof
    lag_centered = lag - float(np.mean(lag))
    sxx = float(np.dot(lag_centered, lag_centered))
    if sxx <= 0.0 or s2 <= 0.0:
        return None, None
    se_lam = math.sqrt(s2 / sxx)
    adf_score = round(lam / se_lam, 4) if se_lam > 0.0 else None
    half_life = round(-math.log(2.0) / lam, 2) if lam < 0.0 else None
    return half_life, adf_score


def compute_pair_stats(
    symbol_a: str,
    symbol_b: str,
    close_a: np.ndarray,
    close_b: np.ndarray,
    *,
    min_obs: int | None = None,
) -> PairResult | None:
    """Compute all pair-trading metrics on aligned positive closing price arrays."""
    minimum = settings.PAIR_MIN_OBS if min_obs is None else min_obs
    valid = np.isfinite(close_a) & np.isfinite(close_b) & (close_a > 0) & (close_b > 0)
    a = close_a[valid]
    b = close_b[valid]
    n = len(a)
    if n < minimum:
        return None

    ratio_series = a / b
    mean = float(np.mean(ratio_series))
    sd = float(np.std(ratio_series, ddof=1))
    if sd <= 0.0:
        return None
    latest_ratio = float(ratio_series[-1])
    z_score = (latest_ratio - mean) / sd

    log_ret_a = np.diff(np.log(a))
    log_ret_b = np.diff(np.log(b))
    std_a = float(np.std(log_ret_a, ddof=1))
    std_b = float(np.std(log_ret_b, ddof=1))
    corr = 0.0 if std_a <= 0.0 or std_b <= 0.0 else float(np.corrcoef(log_ret_a, log_ret_b)[0, 1])

    fit = _ols_slope_intercept(b, a)
    if fit is None:
        return None
    hedge_ratio, intercept = fit
    spread = a - (intercept + hedge_ratio * b)
    half_life, adf_score = _ou_half_life_and_adf(spread)

    return PairResult(
        symbol_a=symbol_a,
        symbol_b=symbol_b,
        observations=n,
        ratio=round(latest_ratio, 4),
        mean=round(mean, 4),
        sd=round(sd, 4),
        z_score=round(z_score, 4),
        return_correlation=round(corr, 4),
        hedge_ratio=round(hedge_ratio, 4),
        half_life=half_life,
        adf_score=adf_score,
    )


def pair_band_series(
    dates: list[date],
    close_a: np.ndarray,
    close_b: np.ndarray,
) -> list[PairBandPoint]:
    """Build ratio, mean, ±2 SD, and Z-score series for chart bands."""
    valid = np.isfinite(close_a) & np.isfinite(close_b) & (close_a > 0) & (close_b > 0)
    a = close_a[valid]
    b = close_b[valid]
    kept_dates = [d for d, ok in zip(dates, valid.tolist(), strict=True) if ok]
    if len(a) < 2:
        return []
    ratio = a / b
    mean = float(np.mean(ratio))
    sd = float(np.std(ratio, ddof=1))
    if sd <= 0.0:
        return []
    upper = mean + 2.0 * sd
    lower = mean - 2.0 * sd
    return [
        PairBandPoint(
            date=d.isoformat() if isinstance(d, date) else str(d),
            ratio=round(float(r), 4),
            mean=round(mean, 4),
            upper_2sd=round(upper, 4),
            lower_2sd=round(lower, 4),
            z_score=round(float((r - mean) / sd), 4),
        )
        for d, r in zip(kept_dates, ratio.tolist(), strict=True)
    ]


def _load_liquid_universe(
    *,
    lookback_days: int,
    universe_size: int,
    as_of: date | None = None,
    symbols_include: set[str] | None = None,
) -> tuple[pd.DataFrame, str | None]:
    """Stream the cache and return a date x symbol close matrix for top liquid EQ stocks."""
    stats: list[tuple[str, float, float]] = []
    chunks: dict[str, pd.Series] = {}
    newest_date: Any = None
    cols = ["symbol", "date", "series", "close", "volume", "market_cap"]
    for batch in iter_stock_batches(columns=cols, until=as_of, last_rows=lookback_days):
        eq = batch[batch["series"] == "EQ"]
        if eq.empty:
            continue
        batch_max = eq["date"].max()
        if newest_date is None or batch_max > newest_date:
            newest_date = batch_max
        for symbol, grp in eq.groupby("symbol", sort=False):
            sym = str(symbol)
            if len(grp) < settings.PAIR_MIN_OBS and (
                symbols_include is None or sym not in symbols_include
            ):
                continue
            closes = grp["close"].to_numpy(dtype=float)
            vols = grp["volume"].to_numpy(dtype=float)
            turnover_20 = float(np.nanmean((closes * vols)[-20:])) if len(grp) else 0.0
            mcap_vals = grp["market_cap"].dropna()
            mcap = float(mcap_vals.iloc[-1]) if len(mcap_vals) else 0.0
            stats.append((sym, mcap, turnover_20))
            chunks[sym] = grp.set_index("date")["close"]

    if not stats:
        return pd.DataFrame(), None

    # Rank by market cap (descending), then 20-day average turnover (descending).
    ranked = sorted(stats, key=lambda item: (item[1], item[2], item[0]), reverse=True)
    selected = [sym for sym, _, _ in ranked[:universe_size]]
    if symbols_include:
        for sym in sorted(symbols_include):
            if sym in chunks and sym not in selected:
                selected.append(sym)
    panel = pd.DataFrame({sym: chunks[sym] for sym in selected}).sort_index()
    if len(panel) > lookback_days:
        panel = panel.iloc[-lookback_days:]
    as_of_str = (
        newest_date.isoformat()
        if hasattr(newest_date, "isoformat")
        else str(newest_date)
        if newest_date is not None
        else None
    )
    return panel, as_of_str


def scan_pairs(
    *,
    lookback_days: int | None = None,
    universe_size: int | None = None,
    min_abs_z: float = 0.0,
    min_correlation: float = 0.5,
    limit: int | None = None,
    symbol_a: str | None = None,
    symbol_b: str | None = None,
    as_of: date | None = None,
) -> PairScanResult:
    """Scan the top liquid EQ universe and return top pairs ranked by |Z-score|."""
    lookback = settings.PAIR_LOOKBACK_DEFAULT if lookback_days is None else lookback_days
    top_n = settings.PAIR_UNIVERSE_DEFAULT if universe_size is None else universe_size
    max_results = settings.PAIR_RESULTS_DEFAULT if limit is None else limit
    include = {symbol_a.upper(), symbol_b.upper()} if symbol_a and symbol_b else None

    panel, as_of_str = _load_liquid_universe(
        lookback_days=lookback,
        universe_size=top_n,
        as_of=as_of,
        symbols_include=include,
    )
    symbols = list(panel.columns)
    if len(symbols) < 2:
        return PairScanResult(as_of=as_of_str, universe_size=len(symbols), pairs=[])

    matrix = panel.to_numpy(dtype=float)
    results: list[PairResult] = []
    for i in range(len(symbols)):
        col_a = matrix[:, i]
        for j in range(i + 1, len(symbols)):
            col_b = matrix[:, j]
            stats = compute_pair_stats(symbols[i], symbols[j], col_a, col_b)
            if stats is None:
                continue
            if abs(stats.z_score) < min_abs_z or stats.return_correlation < min_correlation:
                continue
            results.append(stats)

    results.sort(
        key=lambda r: (abs(r.z_score), r.return_correlation, -(r.adf_score or 0.0)),
        reverse=True,
    )
    bands: list[PairBandPoint] | None = None
    if symbol_a and symbol_b:
        sa, sb = symbol_a.upper(), symbol_b.upper()
        if sa in panel.columns and sb in panel.columns:
            bands = pair_band_series(
                list(panel.index),
                panel[sa].to_numpy(dtype=float),
                panel[sb].to_numpy(dtype=float),
            )
    return PairScanResult(
        as_of=as_of_str,
        universe_size=len(symbols),
        pairs=results[:max_results],
        band_series=bands,
    )
