"""Owner-only admin endpoints (``role == 'owner'``, HTTP 403 otherwise)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends

from api import user_db
from api.routes.auth import require_owner
from api.schemas import AdminOverviewResponse, ErrorResponse

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get(
    "/overview",
    response_model=AdminOverviewResponse,
    responses={code: {"model": ErrorResponse} for code in (401, 403)},
)
def get_admin_overview(
    _owner: Annotated[user_db.AuthUser, Depends(require_owner)],
) -> dict[str, Any]:
    """Return user list and aggregate scan/job counts for the owner."""
    return user_db.admin_overview()
