"""``POST /api/history``: which stocks a condition matched on each of the last days (a grid)."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from api import scanning
from api.limits import condition_size_message
from api.schemas import ErrorResponse, HistoryRequest, HistoryResponse
from config import settings
from src.conditions import ConditionError, parse_condition

router = APIRouter()


def _checked_days(days: int | None) -> int:
    if days is None:
        return settings.API_HISTORY_GRID_DAYS_DEFAULT
    if not 1 <= days <= settings.API_HISTORY_GRID_DAYS_MAX:
        raise HTTPException(
            status_code=422,
            detail=f"days must be between 1 and {settings.API_HISTORY_GRID_DAYS_MAX}",
        )
    return days


def _checked_series(series: list[str] | None) -> list[str] | None:
    if series is None:
        return None
    unknown = [code for code in series if code not in settings.SERIES_LABELS]
    if not series or unknown:
        raise HTTPException(
            status_code=422,
            detail="series must list at least one known series code"
            + (f" (unknown: {', '.join(unknown)})" if unknown else ""),
        )
    return series


@router.post(
    "/history",
    response_model=HistoryResponse,
    responses={code: {"model": ErrorResponse} for code in (408, 422, 429, 503)},
)
def post_history(request: HistoryRequest) -> dict:
    """Run the condition over the last ``days`` trading days and return the stock-by-day grid.

    A plain ``def`` route (FastAPI runs it in its thread pool), one at a time with scans.
    422: bad tree, every rule off, too many parts, ``days`` outside 1..``API_HISTORY_GRID_DAYS_MAX``
    or a bad ``series`` list. 408: the time limit. 429: another scan or history is running
    (``Retry-After`` = ``API_BUSY_RETRY_SECONDS``). 503: there is no cache yet.
    """
    too_big = condition_size_message(request.condition)
    if too_big:
        raise HTTPException(status_code=422, detail=too_big)
    days = _checked_days(request.days)
    series = _checked_series(request.series)
    try:
        condition = parse_condition(request.condition)
        return scanning.run_history(condition, days, series)
    except ConditionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except scanning.ScanTimeLimitError as exc:
        raise HTTPException(status_code=408, detail=str(exc)) from exc
    except scanning.ScanBusyError as exc:
        raise HTTPException(
            status_code=429,
            detail=str(exc),
            headers={"Retry-After": str(settings.API_BUSY_RETRY_SECONDS)},
        ) from exc
