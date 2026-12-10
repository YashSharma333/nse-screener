"""``GET /api/health`` and ``GET /api/meta``. Neither reads any Parquet data."""

from __future__ import annotations

import logging

from fastapi import APIRouter

from api import deps
from api.schemas import ErrorResponse, HealthResponse, MetaResponse, SeriesInfo
from config import settings
from src.common.scan_limit import scan_time_limit

logger = logging.getLogger(__name__)

router = APIRouter()

# One remembered answer: (cache token, response). A new token (the cache was rebuilt) replaces it.
_meta_memory: dict[str, tuple[tuple[float, str], MetaResponse]] = {}


def reset_meta_cache() -> None:
    """Forget the remembered /api/meta answer (used by the tests)."""
    _meta_memory.clear()


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    """Always 200: the API is up even when there is no data yet."""
    try:
        date_text = deps.data_date()
    except (OSError, ValueError) as exc:  # a broken meta file must not break the health check
        logger.warning("health: could not read the data date: %s", exc)
        date_text = None
    return HealthResponse(ok=True, data_date=date_text, stale=deps.is_stale(date_text))


def _build_meta(date_text: str) -> MetaResponse:
    return MetaResponse(
        data_date=date_text,
        series=[
            SeriesInfo(code=code, label=label) for code, label in settings.SERIES_LABELS.items()
        ],
        default_series=list(settings.SCAN_DEFAULT_SERIES),
        time_limit_seconds=scan_time_limit(),
        value_columns_max=settings.SCAN_VALUE_COLUMNS_MAX,
    )


@router.get("/meta", response_model=MetaResponse, responses={503: {"model": ErrorResponse}})
def meta() -> MetaResponse:
    """What the scanner page needs before the first scan; 503 until the cache exists.

    The answer is remembered until ``cache_token()`` changes, so a request reads no file but the
    token's two small ones.
    """
    token = deps.cache_token()
    remembered = _meta_memory.get("meta")
    if remembered is not None and remembered[0] == token:
        return remembered[1]
    date_text = deps.data_date()
    if date_text is None:
        raise deps.NoDataError
    answer = _build_meta(date_text)
    _meta_memory["meta"] = (token, answer)
    return answer
