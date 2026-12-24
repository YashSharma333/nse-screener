"""``GET /api/stocks/{symbol}`` (bars, indicator lines, facts) and ``POST /api/explain``."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from api import stocks
from api.limits import condition_size_message
from api.schemas import (
    ErrorResponse,
    ExplainRequest,
    ExplainResponse,
    StockResponse,
    StockSearchResponse,
)
from config import settings
from src.common.numbers import finite_number
from src.conditions import ConditionError, active_condition, parse_condition
from src.conditions.scan import explain_tree

router = APIRouter()

UNKNOWN_SYMBOL = "Unknown symbol"


def _symbol(text: str) -> str:
    try:
        return stocks.clean_symbol(text)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get(
    "/stocks/search",
    response_model=StockSearchResponse,
    responses={code: {"model": ErrorResponse} for code in (422, 503)},
)
def search_stocks(q: str = "", limit: int = 12) -> dict[str, Any]:
    """Search NSE symbols (prefix matches first, then substring matches)."""
    if not 1 <= limit <= 50:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 50")
    cleaned = q.strip().upper()
    if not cleaned:
        return {"query": "", "symbols": []}
    return {"query": cleaned, "symbols": stocks.search_symbols(cleaned, limit=limit)}


@router.get(
    "/stocks/{symbol}",
    response_model=StockResponse,
    responses={code: {"model": ErrorResponse} for code in (404, 422, 503)},
)
def get_stock(symbol: str, days: int | None = None) -> dict[str, Any]:
    """The newest ``days`` bars of one stock, indicator lines aligned to them, and facts.

    404: unknown symbol. 422: odd symbol or ``days`` outside 1..``API_HISTORY_DAYS_MAX``.
    503: there is no cache yet.
    """
    clean = _symbol(symbol)
    if days is None:
        days = settings.API_STOCK_DAYS_DEFAULT
    if not 1 <= days <= settings.API_HISTORY_DAYS_MAX:
        raise HTTPException(
            status_code=422,
            detail=f"days must be between 1 and {settings.API_HISTORY_DAYS_MAX}",
        )
    try:
        return stocks.stock_detail(clean, days)
    except stocks.UnknownSymbolError as exc:
        raise HTTPException(status_code=404, detail=UNKNOWN_SYMBOL) from exc


@router.post(
    "/explain",
    response_model=ExplainResponse,
    responses={code: {"model": ErrorResponse} for code in (404, 422, 503)},
)
def post_explain(request: ExplainRequest) -> dict[str, Any]:
    """One line per rule of the condition, judged on the stock's newest day.

    The whole history of that one stock is read (never trimmed: an EMA or RSI starts at the
    first row, so a shorter history would change its numbers).
    """
    clean = _symbol(request.symbol)
    too_big = condition_size_message(request.condition)
    if too_big:
        raise HTTPException(status_code=422, detail=too_big)
    try:
        condition = parse_condition(request.condition)
        active_condition(condition)
        history = stocks.load_history(clean, specs=())
        lines = explain_tree(condition, history)
    except ConditionError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except stocks.UnknownSymbolError as exc:
        raise HTTPException(status_code=404, detail=UNKNOWN_SYMBOL) from exc
    for line in lines:
        line["left"] = finite_number(line["left"])
        line["right"] = finite_number(line["right"])
    return {"lines": lines}
