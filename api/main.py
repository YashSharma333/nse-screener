"""The FastAPI app: ``uvicorn api.main:app``. Every route lives under ``/api``."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from api import deps
from api.routes import (
    admin,
    auth,
    backtests,
    conditions,
    history,
    meta,
    pair_trading,
    scan,
    stocks,
    user_scans,
    user_strategies,
    watchlist,
)


def _no_data(_request: Request, _exc: deps.NoDataError) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": deps.NO_DATA_MESSAGE})


logger = logging.getLogger(__name__)

SERVER_ERROR_MESSAGE = "Something went wrong on the server."
SCAN_BODY_MESSAGE = "The body must be an object with a 'condition' that is an object"


def _readable(exc: RequestValidationError) -> str:
    """FastAPI's error list as one sentence: "days: Input should be a valid integer"."""
    return "; ".join(
        ".".join(str(step) for step in error["loc"][1:] if isinstance(step, str))
        + ": "
        + error["msg"]
        for error in exc.errors()
    )


def _only_the_body_or_condition(exc: RequestValidationError) -> bool:
    """True when every mistake is "no object" or "no condition object" (not another field)."""
    return all(error["loc"] in (("body",), ("body", "condition")) for error in exc.errors())


async def _bad_request(_request: Request, exc: RequestValidationError) -> JSONResponse:
    """A bad request on any /api route gets one readable string, never FastAPI's list."""
    detail = SCAN_BODY_MESSAGE if _only_the_body_or_condition(exc) else _readable(exc)
    return JSONResponse(status_code=422, content={"detail": detail})


async def _unexpected(request: Request, exc: Exception) -> JSONResponse:
    """Any other error: log it, answer JSON, and never show paths or messages to the caller."""
    logger.error("Unhandled error on %s", request.url.path, exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": SERVER_ERROR_MESSAGE})


def create_app() -> FastAPI:
    """Build the app. Nothing heavy happens here: no cache is read until a request comes."""
    app = FastAPI(
        title="NSE Screener API",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    app.add_exception_handler(deps.NoDataError, _no_data)
    app.add_exception_handler(RequestValidationError, _bad_request)
    app.add_exception_handler(Exception, _unexpected)
    app.include_router(auth.router, prefix="/api")
    app.include_router(admin.router, prefix="/api")
    app.include_router(meta.router, prefix="/api")
    app.include_router(scan.router, prefix="/api")
    app.include_router(history.router, prefix="/api")
    app.include_router(pair_trading.router, prefix="/api")
    app.include_router(backtests.router, prefix="/api")
    app.include_router(conditions.router, prefix="/api")
    app.include_router(user_scans.router, prefix="/api")
    app.include_router(user_strategies.router, prefix="/api")
    app.include_router(watchlist.router, prefix="/api")
    app.include_router(stocks.router, prefix="/api")
    return app


app = create_app()
