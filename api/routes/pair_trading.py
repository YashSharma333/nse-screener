"""``POST /api/pair-trading``: statistical pair scan over the liquid EQ universe."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from fastapi import APIRouter, HTTPException

from api import deps
from api.schemas import ErrorResponse, PairTradingRequest, PairTradingResponse
from config import settings
from src.pairs import scan_pairs

router = APIRouter()


@router.post(
    "/pair-trading",
    response_model=PairTradingResponse,
    responses={code: {"model": ErrorResponse} for code in (422, 503)},
)
def post_pair_trading(request: PairTradingRequest) -> dict[str, Any]:
    """Scan the top liquid EQ stocks for mean-reverting pairs (read-only)."""
    lookback = (
        settings.PAIR_LOOKBACK_DEFAULT if request.lookback_days is None else request.lookback_days
    )
    if not settings.PAIR_LOOKBACK_MIN <= lookback <= settings.PAIR_LOOKBACK_MAX:
        raise HTTPException(
            status_code=422,
            detail=(
                f"lookback_days must be between {settings.PAIR_LOOKBACK_MIN} "
                f"and {settings.PAIR_LOOKBACK_MAX}"
            ),
        )
    universe = (
        settings.PAIR_UNIVERSE_DEFAULT if request.universe_size is None else request.universe_size
    )
    if not 2 <= universe <= settings.PAIR_UNIVERSE_MAX:
        raise HTTPException(
            status_code=422,
            detail=f"universe_size must be between 2 and {settings.PAIR_UNIVERSE_MAX}",
        )
    limit = settings.PAIR_RESULTS_DEFAULT if request.limit is None else request.limit
    if not 1 <= limit <= settings.PAIR_RESULTS_MAX:
        raise HTTPException(
            status_code=422,
            detail=f"limit must be between 1 and {settings.PAIR_RESULTS_MAX}",
        )
    if request.min_abs_z < 0:
        raise HTTPException(status_code=422, detail="min_abs_z must not be negative")
    if not -1.0 <= request.min_correlation <= 1.0:
        raise HTTPException(status_code=422, detail="min_correlation must be between -1 and 1")
    if (request.symbol_a is None) != (request.symbol_b is None):
        raise HTTPException(
            status_code=422,
            detail="Provide both symbol_a and symbol_b together",
        )
    if not settings.INDICATORS_CACHE_PATH.is_file():
        raise deps.NoDataError()

    result = scan_pairs(
        lookback_days=lookback,
        universe_size=universe,
        min_abs_z=request.min_abs_z,
        min_correlation=request.min_correlation,
        limit=limit,
        symbol_a=request.symbol_a,
        symbol_b=request.symbol_b,
    )
    return asdict(result)
