"""``GET /api/backtests``: saved backtest runs (written by the command line), read-only."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from api import backtests
from api.routes.auth import require_user
from api.schemas import (
    BacktestEquityResponse,
    BacktestListItem,
    BacktestRunResponse,
    BacktestTradesResponse,
    ErrorResponse,
)
from config import settings

router = APIRouter(dependencies=[Depends(require_user)])

UNKNOWN_RUN = "Unknown backtest run"
# 422 is declared because FastAPI adds one to every route with parameters; its body is the same
# one-sentence ErrorResponse as everywhere else.
_AUTH_ONLY = {401: {"model": ErrorResponse}}
_NOT_FOUND = {code: {"model": ErrorResponse} for code in (401, 404, 422)}


def _unknown() -> HTTPException:
    return HTTPException(status_code=404, detail=UNKNOWN_RUN)


@router.get("/backtests", response_model=list[BacktestListItem], responses=_AUTH_ONLY)
def get_backtests() -> list[dict[str, Any]]:
    """Every saved run, newest first, without its strategy and rates. ``[]`` when none."""
    return backtests.list_records()


@router.get("/backtests/{run_id}", response_model=BacktestRunResponse, responses=_NOT_FOUND)
def get_backtest(run_id: str) -> dict[str, Any]:
    """One saved run: the strategy, the resolved cost rates, parameters, skips and the summary."""
    try:
        return backtests.read_record(run_id)
    except backtests.UnknownRunError as exc:
        raise _unknown() from exc


@router.get(
    "/backtests/{run_id}/trades",
    response_model=BacktestTradesResponse,
    responses=_NOT_FOUND,
)
def get_backtest_trades(
    run_id: str,
    limit: int | None = None,
    offset: int = 0,
    sort: str = "entry_date",
    descending: bool = False,
    series: str | None = None,
) -> dict[str, Any]:
    """A page of the run's trades. 422: ``limit`` outside 1..``API_BACKTEST_TRADES_MAX``, a
    negative ``offset``, an unknown ``sort`` column or ``series`` code. 404: no such run."""
    if limit is None:
        limit = settings.API_BACKTEST_TRADES_DEFAULT
    if not 1 <= limit <= settings.API_BACKTEST_TRADES_MAX:
        raise HTTPException(
            status_code=422,
            detail=f"limit must be between 1 and {settings.API_BACKTEST_TRADES_MAX}",
        )
    if offset < 0:
        raise HTTPException(status_code=422, detail="offset must not be negative")
    if sort not in backtests.TRADE_COLUMNS:
        raise HTTPException(
            status_code=422, detail=f"sort must be one of: {', '.join(backtests.TRADE_COLUMNS)}"
        )
    if series is not None and series not in settings.SERIES_LABELS:
        raise HTTPException(status_code=422, detail=f"unknown series code {series!r}")
    try:
        return backtests.trades_page(
            run_id, limit=limit, offset=offset, sort=sort, descending=descending, series=series
        )
    except backtests.UnknownRunError as exc:
        raise _unknown() from exc


@router.get(
    "/backtests/{run_id}/equity", response_model=BacktestEquityResponse, responses=_NOT_FOUND
)
def get_backtest_equity(run_id: str) -> dict[str, Any]:
    """The run's daily equity, cash and open positions as parallel lists."""
    try:
        return backtests.equity(run_id)
    except backtests.UnknownRunError as exc:
        raise _unknown() from exc
