"""``POST /api/conditions/check``: is this condition valid, and how does it read.

Reads no market data. A mistake in the condition is an answer (``ok`` false with the mistakes),
never an HTTP error: the rule builder calls this on every edit.
"""

from __future__ import annotations

import itertools
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import ValidationError

from api.catalog import build_catalog
from api.limits import condition_size_message
from api.schemas import (
    CatalogResponse,
    CheckError,
    CheckRequest,
    CheckResponse,
    ConditionLine,
    SavedScan,
)
from config import settings
from src.conditions import ConditionError, active_condition, condition_to_dict
from src.conditions.describe import describe_line
from src.conditions.nodes import validate_condition
from src.conditions.paths import active_parts
from src.strategies.library import read_library

router = APIRouter()

NOT_AN_OBJECT = "A condition is an object with a type"
NOT_JSON = "The body is not valid JSON"
BAD_CHECK_BODY = "The body must be an object with a 'condition'"


def condition_lines(condition: Any) -> list[ConditionLine]:
    """One line per true/false part of a valid tree, switched-off parts included."""
    return [
        ConditionLine(path=path, text=describe_line(part), on=active is not None)
        for path, part, active in active_parts(condition)
    ]


def _path(loc: tuple[int | str, ...]) -> str:
    """Only the list indexes that directly follow "children", joined by "." ("1.0")."""
    return ".".join(
        str(step)
        for before, step in itertools.pairwise(loc)
        if before == "children" and isinstance(step, int)
    )


def _errors(error: ValidationError) -> list[CheckError]:
    """One error per distinct (path, message), at most ``API_CHECK_ERRORS_MAX``."""
    seen: set[tuple[str, str]] = set()
    errors: list[CheckError] = []
    for item in error.errors():
        key = (_path(item["loc"]), item["msg"].removeprefix("Value error, "))
        if key in seen:
            continue
        seen.add(key)
        errors.append(CheckError(path=key[0], message=key[1]))
        if len(errors) >= settings.API_CHECK_ERRORS_MAX:
            break
    return errors


def _failed(*errors: CheckError) -> CheckResponse:
    return CheckResponse(ok=False, lines=[], errors=list(errors))


@router.get("/scans", response_model=list[SavedScan])
def get_scans() -> list[SavedScan]:
    """Generic public starter scans (ordered by file name).

    Private owner strategies live in ``strategies/library/`` and are seeded into ``user_scans``
    (never served publicly). A broken file is skipped with a warning. ``last_count`` stays None
    until nightly results are stored (roadmap N-2b).
    """
    return [
        SavedScan(
            id=stem,
            name=spec.name,
            description=spec.description,
            condition=condition_to_dict(spec.entry.condition),
            lines=condition_lines(spec.entry.condition),
            last_count=None,
        )
        for stem, spec in read_library(Path(settings.STRATEGY_PUBLIC_DIR))
    ]


@router.get("/catalog", response_model=CatalogResponse, response_model_exclude_none=True)
def get_catalog() -> dict[str, Any]:
    """What the rule builder may offer. Reads only the small benchmarks file."""
    return build_catalog()


@router.post(
    "/conditions/check",
    response_model=CheckResponse,
    # The body is read by hand (see below), so the request schema is stated here.
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {"schema": CheckRequest.model_json_schema()}},
        }
    },
)
async def check_condition(request: Request) -> CheckResponse:
    """Validate a condition tree and describe each of its rules; always status 200.

    The body is read here, not by FastAPI, so a body that is not JSON, not an object or has no
    ``condition`` is an ``ok: false`` answer like any other mistake, never a 422.
    """
    try:
        body = await request.json()
    except ValueError:  # invalid JSON, or bytes that are not text
        return _failed(CheckError(path="", message=NOT_JSON))
    if not isinstance(body, dict) or "condition" not in body:
        return _failed(CheckError(path="", message=BAD_CHECK_BODY))
    return await run_in_threadpool(_check, body["condition"])


def _check(body: Any) -> CheckResponse:
    """The answer for one condition (any JSON)."""
    if not isinstance(body, dict) or "type" not in body:
        return _failed(CheckError(path="", message=NOT_AN_OBJECT))
    too_big = condition_size_message(body)
    if too_big:
        return _failed(CheckError(path="", message=too_big))
    try:
        condition = validate_condition(body)
    except ValidationError as error:
        return CheckResponse(ok=False, lines=[], errors=_errors(error))
    try:
        active_condition(condition)
    except ConditionError as exc:
        return _failed(CheckError(path="", message=str(exc)))
    return CheckResponse(ok=True, lines=condition_lines(condition), errors=[])
