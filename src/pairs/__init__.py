"""Statistical pair-trading scanner over the liquid EQ universe (Phase 7C)."""

from src.pairs.scanner import (
    PairBandPoint,
    PairResult,
    PairScanResult,
    compute_pair_stats,
    pair_band_series,
    scan_pairs,
)

__all__ = [
    "PairBandPoint",
    "PairResult",
    "PairScanResult",
    "compute_pair_stats",
    "pair_band_series",
    "scan_pairs",
]
