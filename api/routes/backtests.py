"""``GET /api/backtests``: saved backtest runs (written by the command line), read-only."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from api import backtests, user_db
from api.routes.auth import require_user
from api.schemas import (
    BacktestEquityResponse,
    BacktestJobCreateRequest,
    BacktestJobResponse,
    BacktestListItem,
    BacktestRunResponse,
    BacktestTradesResponse,
    ErrorResponse,
)
from config import settings

router = APIRouter(dependencies=[Depends(require_user)])

UNKNOWN_RUN = "Unknown backtest run"
UNKNOWN_JOB = "Unknown backtest job"
# 422 is declared because FastAPI adds one to every route with parameters; its body is the same
# one-sentence ErrorResponse as everywhere else.
_AUTH_ONLY = {401: {"model": ErrorResponse}}
_AUTH_422 = {code: {"model": ErrorResponse} for code in (401, 422)}
_NOT_FOUND = {code: {"model": ErrorResponse} for code in (401, 404, 422)}
_CANCEL_ERRORS = {code: {"model": ErrorResponse} for code in (401, 404, 409, 422)}
_CURRENT_USER = Depends(require_user)


def _unknown() -> HTTPException:
    return HTTPException(status_code=404, detail=UNKNOWN_RUN)


def _job_to_response(job: user_db.BacktestJobRow) -> dict[str, Any]:
    return {
        "id": job.id,
        "name": job.name,
        "status": job.status,
        "params": job.params,
        "run_id": job.run_id,
        "error_message": job.error_message,
        "created_at": job.created_at,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
    }


def _can_view_run(user: user_db.AuthUser, run_id: str) -> bool:
    if user.role == "owner":
        return True
    return run_id in user_db.user_run_ids(user.id)


@router.get("/backtests", response_model=list[BacktestListItem], responses=_AUTH_422)
def get_backtests(
    show_all: bool = False,
    user: user_db.AuthUser = _CURRENT_USER,
) -> list[dict[str, Any]]:
    """Saved runs visible to the signed-in user (owner sees legacy CLI runs and optional all)."""
    records = backtests.list_records()
    if user.role == "owner" and show_all:
        return records
    owned = user_db.user_run_ids(user.id)
    if user.role == "owner":
        assigned = user_db.all_assigned_run_ids()
        return [r for r in records if r["run_id"] in owned or r["run_id"] not in assigned]
    return [r for r in records if r["run_id"] in owned]


@router.get("/backtests/jobs", response_model=list[BacktestJobResponse], responses=_AUTH_ONLY)
def get_backtest_jobs(user: user_db.AuthUser = _CURRENT_USER) -> list[dict[str, Any]]:
    """Backtest queue jobs submitted by the signed-in user, newest first."""
    return [_job_to_response(job) for job in user_db.list_backtest_jobs(user.id)]


@router.post(
    "/backtests/jobs",
    response_model=BacktestJobResponse,
    status_code=201,
    responses=_AUTH_422,
)
def post_backtest_job(
    body: BacktestJobCreateRequest,
    user: user_db.AuthUser = _CURRENT_USER,
) -> dict[str, Any]:
    """Queue a new backtest job for the single-job worker (login required)."""
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="name must not be empty")
    if not all(k in body.strategy for k in ("name", "entry", "exit")):
        raise HTTPException(
            status_code=422,
            detail="strategy must include 'name', 'entry', and 'exit'",
        )
    if body.capital is not None and body.capital <= 0:
        raise HTTPException(status_code=422, detail="capital must be above zero")
    if body.series is not None:
        unknown = [code for code in body.series if code not in settings.SERIES_LABELS]
        if unknown:
            raise HTTPException(status_code=422, detail=f"unknown series code {unknown[0]!r}")
    params = {
        "start": body.start,
        "end": body.end,
        "capital": body.capital,
        "series": body.series,
        "include_stcg": body.include_stcg,
        "include_dividends": body.include_dividends,
    }
    job = user_db.create_backtest_job(
        user_id=user.id,
        name=name,
        strategy=body.strategy,
        params=params,
    )
    return _job_to_response(job)


@router.get(
    "/backtests/jobs/{job_id}",
    response_model=BacktestJobResponse,
    responses=_NOT_FOUND,
)
def get_backtest_job(
    job_id: int,
    user: user_db.AuthUser = _CURRENT_USER,
) -> dict[str, Any]:
    """Status of one backtest job owned by the signed-in user."""
    job = user_db.get_backtest_job(user_id=user.id, job_id=job_id)
    if job is None:
        raise HTTPException(status_code=404, detail=UNKNOWN_JOB)
    return _job_to_response(job)


@router.post(
    "/backtests/jobs/{job_id}/cancel",
    response_model=BacktestJobResponse,
    responses=_CANCEL_ERRORS,
)
def cancel_backtest_job(
    job_id: int,
    user: user_db.AuthUser = _CURRENT_USER,
) -> dict[str, Any]:
    """Cancel a queued backtest job owned by the signed-in user."""
    existing = user_db.get_backtest_job(user_id=user.id, job_id=job_id)
    if existing is None:
        raise HTTPException(status_code=404, detail=UNKNOWN_JOB)
    cancelled = user_db.cancel_backtest_job(user_id=user.id, job_id=job_id)
    if cancelled is None:
        raise HTTPException(status_code=409, detail="Only queued jobs can be cancelled")
    return _job_to_response(cancelled)


@router.get("/backtests/{run_id}", response_model=BacktestRunResponse, responses=_NOT_FOUND)
def get_backtest(
    run_id: str,
    user: user_db.AuthUser = _CURRENT_USER,
) -> dict[str, Any]:
    """One saved run: the strategy, the resolved cost rates, parameters, skips and the summary."""
    if not _can_view_run(user, run_id):
        raise _unknown()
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
    user: user_db.AuthUser = _CURRENT_USER,
) -> dict[str, Any]:
    """A page of the run's trades. 422: ``limit`` outside 1..``API_BACKTEST_TRADES_MAX``, a
    negative ``offset``, an unknown ``sort`` column or ``series`` code. 404: no such run."""
    if not _can_view_run(user, run_id):
        raise _unknown()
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
def get_backtest_equity(
    run_id: str,
    user: user_db.AuthUser = _CURRENT_USER,
) -> dict[str, Any]:
    """The run's daily equity, cash and open positions as parallel lists."""
    if not _can_view_run(user, run_id):
        raise _unknown()
    try:
        return backtests.equity(run_id)
    except backtests.UnknownRunError as exc:
        raise _unknown() from exc
