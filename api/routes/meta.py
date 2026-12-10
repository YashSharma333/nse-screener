"""``GET /api/health`` and ``GET /api/meta``. Neither reads any Parquet data."""

from __future__ import annotations

import logging

from fastapi import APIRouter

from api import deps
from api.schemas import HealthResponse

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Always 200: the API is up even when there is no data yet."""
    try:
        date_text = deps.data_date()
    except (OSError, ValueError) as exc:  # a broken meta file must not break the health check
        logger.warning("health: could not read the data date: %s", exc)
        date_text = None
    return HealthResponse(ok=True, data_date=date_text, stale=deps.is_stale(date_text))
