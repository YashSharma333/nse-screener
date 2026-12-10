"""``POST /api/scan``: scan the newest day with a condition tree."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from api import scanning
from api.limits import condition_size_message
from api.schemas import ErrorResponse, ScanRequest, ScanResponse
from config import settings
from src.conditions import ConditionError, parse_condition

router = APIRouter()


@router.post(
    "/scan",
    response_model=ScanResponse,
    responses={code: {"model": ErrorResponse} for code in (408, 422, 429, 503)},
)
def post_scan(request: ScanRequest) -> dict:
    """Run one scan. A plain ``def`` route: FastAPI runs it in its thread pool.

    422: the tree is invalid or has every rule switched off. 408: the scan hit the time limit.
    429: another scan is running (``Retry-After`` = ``API_BUSY_RETRY_SECONDS``).
    503: there is no cache yet.
    """
    too_big = condition_size_message(request.condition)
    if too_big:
        raise HTTPException(status_code=422, detail=too_big)
    try:
        condition = parse_condition(request.condition)
        return scanning.run_scan(condition)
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
