"""The FastAPI app: ``uvicorn api.main:app``. Every route lives under ``/api``."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from api import deps
from api.routes import conditions, meta, scan


def _no_data(_request: Request, _exc: deps.NoDataError) -> JSONResponse:
    return JSONResponse(status_code=503, content={"detail": deps.NO_DATA_MESSAGE})


def create_app() -> FastAPI:
    """Build the app. Nothing heavy happens here: no cache is read until a request comes."""
    app = FastAPI(
        title="NSE Screener API",
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        redoc_url=None,
    )
    app.add_exception_handler(deps.NoDataError, _no_data)
    app.include_router(meta.router, prefix="/api")
    app.include_router(scan.router, prefix="/api")
    app.include_router(conditions.router, prefix="/api")
    return app


app = create_app()
