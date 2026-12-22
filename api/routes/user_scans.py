"""Private per-user saved scans (login required for every endpoint; 401 for guests)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ValidationError

from api import user_db
from api.limits import condition_size_message
from api.routes.auth import require_user
from api.routes.conditions import condition_lines
from api.schemas import (
    ErrorResponse,
    UserScanCreateRequest,
    UserScanImportRequest,
    UserScanImportResponse,
    UserScanResponse,
    UserScanUpdateRequest,
)
from src.conditions.nodes import validate_condition

router = APIRouter(dependencies=[Depends(require_user)], tags=["user-scans"])


def _validate_tree(body: dict[str, Any]) -> None:
    too_big = condition_size_message(body)
    if too_big:
        raise HTTPException(status_code=422, detail=too_big)
    try:
        validate_condition(body)
    except ValidationError as exc:
        msg = exc.errors()[0]["msg"].removeprefix("Value error, ")
        raise HTTPException(status_code=422, detail=msg) from exc


def _to_response(row: user_db.UserScanRow) -> UserScanResponse:
    tree = validate_condition(row.condition)
    return UserScanResponse(
        id=row.id,
        name=row.name,
        description=row.description,
        condition=row.condition,
        series_default=row.series_default,
        lines=condition_lines(tree),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


CurrentUser = Annotated[user_db.AuthUser, Depends(require_user)]


_AUTH_ERR = {401: {"model": ErrorResponse}}
_AUTH_422 = {code: {"model": ErrorResponse} for code in (401, 422)}
_AUTH_404_422 = {code: {"model": ErrorResponse} for code in (401, 404, 422)}


@router.get("/my-scans", response_model=list[UserScanResponse], responses=_AUTH_ERR)
def list_my_scans(user: CurrentUser) -> list[UserScanResponse]:
    """List the signed-in user's private saved scans, newest first."""
    return [_to_response(r) for r in user_db.list_user_scans(user.id)]


@router.post("/scans", response_model=UserScanResponse, status_code=201, responses=_AUTH_422)
def create_scan(
    payload: UserScanCreateRequest,
    user: CurrentUser,
) -> UserScanResponse:
    """Create a private saved scan owned by the signed-in user."""
    _validate_tree(payload.condition)
    row = user_db.create_user_scan(
        user_id=user.id,
        name=payload.name,
        description=payload.description,
        condition=payload.condition,
        series_default=payload.series_default,
    )
    return _to_response(row)


@router.patch("/scans/{scan_id}", response_model=UserScanResponse, responses=_AUTH_404_422)
def update_scan(
    scan_id: int,
    payload: UserScanUpdateRequest,
    user: CurrentUser,
) -> UserScanResponse:
    """Update a saved scan owned by the signed-in user."""
    if payload.condition is not None:
        _validate_tree(payload.condition)
    row = user_db.update_user_scan(
        user_id=user.id,
        scan_id=scan_id,
        name=payload.name,
        description=payload.description,
        condition=payload.condition,
        series_default=payload.series_default,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Scan not found.")
    return _to_response(row)


@router.delete("/scans/{scan_id}", responses=_AUTH_404_422)
def delete_scan(
    scan_id: int,
    user: CurrentUser,
) -> dict[str, bool]:
    """Delete a saved scan owned by the signed-in user."""
    deleted = user_db.delete_user_scan(user_id=user.id, scan_id=scan_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Scan not found.")
    return {"ok": True}


@router.post("/scans/import", response_model=UserScanImportResponse, responses=_AUTH_422)
def import_local_scans(
    payload: UserScanImportRequest,
    user: CurrentUser,
) -> UserScanImportResponse:
    """One-click import of existing browser ``localStorage`` scans into the user's account."""
    if len(payload.scans) > 500:
        raise HTTPException(status_code=422, detail="At most 500 scans can be imported at once.")
    items: list[dict[str, Any]] = []
    for scan in payload.scans:
        _validate_tree(scan.condition)
        items.append(scan.model_dump())
    imported, skipped = user_db.import_user_scans(user.id, items)
    return UserScanImportResponse(imported=imported, skipped=skipped)
