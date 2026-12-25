"""Per-user server-synced watchlist routes (login required; 401 for guests)."""

from __future__ import annotations

import re
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from api import user_db
from api.routes.auth import require_user
from api.schemas import ErrorResponse

router = APIRouter(dependencies=[Depends(require_user)], tags=["watchlist"])

CurrentUser = Annotated[user_db.AuthUser, Depends(require_user)]

_SYMBOL_RE = re.compile(r"^[A-Z0-9&_-]{1,20}$")
_AUTH_ERR = {401: {"model": ErrorResponse}}
_AUTH_422 = {code: {"model": ErrorResponse} for code in (401, 422)}


class WatchlistItemRequest(BaseModel):
    """Body of ``POST /api/watchlist``."""

    symbol: str


class WatchlistResponse(BaseModel):
    """Sorted list of symbols in the signed-in user's watchlist."""

    symbols: list[str]


def _normalize_symbol(raw: str) -> str:
    clean = raw.strip().upper()
    if not _SYMBOL_RE.fullmatch(clean):
        raise HTTPException(status_code=422, detail="Enter a valid NSE symbol.")
    return clean


@router.get("/watchlist", response_model=WatchlistResponse, responses=_AUTH_ERR)
def get_watchlist(user: CurrentUser) -> WatchlistResponse:
    """List starred symbols owned by the signed-in user."""
    return WatchlistResponse(symbols=user_db.list_watchlist_symbols(user.id))


@router.post("/watchlist", response_model=WatchlistResponse, responses=_AUTH_422)
def add_to_watchlist(payload: WatchlistItemRequest, user: CurrentUser) -> WatchlistResponse:
    """Add a symbol to the signed-in user's watchlist (idempotent)."""
    symbol = _normalize_symbol(payload.symbol)
    return WatchlistResponse(symbols=user_db.add_watchlist_symbol(user.id, symbol))


@router.delete("/watchlist/{symbol}", response_model=WatchlistResponse, responses=_AUTH_422)
def remove_from_watchlist(symbol: str, user: CurrentUser) -> WatchlistResponse:
    """Remove a symbol from the signed-in user's watchlist (idempotent)."""
    clean = _normalize_symbol(symbol)
    return WatchlistResponse(symbols=user_db.remove_watchlist_symbol(user.id, clean))
