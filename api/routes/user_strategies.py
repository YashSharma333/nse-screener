"""Per-user saved backtest strategy preset routes (login required; 401 for guests)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field

from api import user_db
from api.routes.auth import require_user
from api.schemas import ErrorResponse

router = APIRouter(dependencies=[Depends(require_user)], tags=["strategies"])

CurrentUser = Annotated[user_db.AuthUser, Depends(require_user)]

_AUTH_ERR = {401: {"model": ErrorResponse}}
_AUTH_422 = {code: {"model": ErrorResponse} for code in (401, 422)}
_AUTH_404_422 = {code: {"model": ErrorResponse} for code in (401, 404, 422)}


class UserStrategyResponse(BaseModel):
    """Serialized saved backtest strategy preset owned by the signed-in user."""

    id: int
    name: str
    description: str
    strategy: dict[str, Any]
    created_at: str
    updated_at: str


class CreateUserStrategyRequest(BaseModel):
    """Body of ``POST /api/my-strategies``."""

    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=1000)
    strategy: dict[str, Any]


class UpdateUserStrategyRequest(BaseModel):
    """Body of ``PATCH /api/my-strategies/{strategy_id}``."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    strategy: dict[str, Any] | None = None


class DuplicateUserStrategyRequest(BaseModel):
    """Optional body of ``POST /api/my-strategies/{strategy_id}/duplicate``."""

    name: str | None = Field(default=None, min_length=1, max_length=200)


def _to_response(row: user_db.UserStrategyRow) -> UserStrategyResponse:
    return UserStrategyResponse(
        id=row.id,
        name=row.name,
        description=row.description,
        strategy=row.strategy,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


@router.get("/my-strategies", response_model=list[UserStrategyResponse], responses=_AUTH_ERR)
def list_my_strategies(user: CurrentUser) -> list[UserStrategyResponse]:
    """List saved strategy presets owned by the signed-in user."""
    return [_to_response(r) for r in user_db.list_user_strategies(user.id)]


@router.post(
    "/my-strategies",
    response_model=UserStrategyResponse,
    status_code=201,
    responses=_AUTH_422,
)
def create_my_strategy(
    payload: CreateUserStrategyRequest, user: CurrentUser
) -> UserStrategyResponse:
    """Save a new backtest strategy preset for the signed-in user."""
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Strategy name cannot be empty.")
    row = user_db.create_user_strategy(
        user.id,
        name=name,
        description=payload.description,
        strategy=payload.strategy,
    )
    return _to_response(row)


@router.patch(
    "/my-strategies/{strategy_id}",
    response_model=UserStrategyResponse,
    responses=_AUTH_404_422,
)
def update_my_strategy(
    strategy_id: int, payload: UpdateUserStrategyRequest, user: CurrentUser
) -> UserStrategyResponse:
    """Edit a saved strategy preset owned by the signed-in user."""
    if payload.name is not None and not payload.name.strip():
        raise HTTPException(status_code=422, detail="Strategy name cannot be empty.")
    row = user_db.update_user_strategy(
        user.id,
        strategy_id,
        name=payload.name,
        description=payload.description,
        strategy=payload.strategy,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Strategy not found.")
    return _to_response(row)


@router.post(
    "/my-strategies/{strategy_id}/duplicate",
    response_model=UserStrategyResponse,
    status_code=201,
    responses=_AUTH_404_422,
)
def duplicate_my_strategy(
    strategy_id: int,
    user: CurrentUser,
    payload: DuplicateUserStrategyRequest | None = None,
) -> UserStrategyResponse:
    """Duplicate a saved strategy preset owned by the signed-in user."""
    row = user_db.duplicate_user_strategy(
        user.id,
        strategy_id,
        name=payload.name if payload is not None else None,
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Strategy not found.")
    return _to_response(row)


@router.delete(
    "/my-strategies/{strategy_id}",
    status_code=204,
    responses=_AUTH_404_422,
)
def delete_my_strategy(strategy_id: int, user: CurrentUser) -> Response:
    """Delete a saved strategy preset owned by the signed-in user."""
    deleted = user_db.delete_user_strategy(user.id, strategy_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Strategy not found.")
    return Response(status_code=204)
