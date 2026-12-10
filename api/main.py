"""The FastAPI app: ``uvicorn api.main:app``. Every route lives under ``/api``."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from api import deps
from api.routes import conditions, meta, scan


def _no_data(_request: Request, _exc: deps.NoDataError) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": deps.NO_DATA_MESSAGE})


SCAN_BODY_MESSAGE = "The body must be an object with a 'condition' that is an object"


async def _bad_body(request: Request, exc: RequestValidationError) -> JSONResponse:
    """/api/scan: a body of the wrong shape gets one readable sentence, not FastAPI's list."""
    if request.url.path == "/api/scan":
        return JSONResponse(status_code=422, content={"detail": SCAN_BODY_MESSAGE})
    return await request_validation_exception_handler(request, exc)


def create_app() -> FastAPI:
    """Build the app. Nothing heavy happens here: no cache is read until a request comes."""
    app = FastAPI(
        title="NSE Screener API",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    app.add_exception_handler(deps.NoDataError, _no_data)
    app.add_exception_handler(RequestValidationError, _bad_body)
    app.include_router(meta.router, prefix="/api")
    app.include_router(scan.router, prefix="/api")
    app.include_router(conditions.router, prefix="/api")
    return app


app = create_app()
