"""Response models of the API. They also feed the generated TypeScript types."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """Is the API up, and how old is the data."""

    ok: bool
    data_date: str | None
    stale: bool


class SeriesInfo(BaseModel):
    """One NSE series code and its readable name."""

    code: str
    label: str


class MetaResponse(BaseModel):
    """What the scanner page needs before the first scan."""

    data_date: str
    series: list[SeriesInfo]
    default_series: list[str]
    time_limit_seconds: float
    value_columns_max: int


class ScanRequest(BaseModel):
    """The body of ``POST /api/scan``: a condition tree (checked by ``parse_condition``)."""

    condition: dict[str, Any]


class ScanRow(BaseModel):
    """One matching stock on the scan day. A number that is not known is ``None``."""

    symbol: str
    series: str
    close: float | None
    change_1d: float | None
    market_cap_crore: float | None
    values: dict[str, float | None]


class ScanResponse(BaseModel):
    """The answer of one scan: every matching series, plus counts for the per-rule badges."""

    day: str
    stocks_scanned: int
    series_stocks: dict[str, int]
    seconds: float
    value_columns: list[str]
    rows: list[ScanRow]
    part_counts: dict[str, dict[str, int]]


class CheckRequest(BaseModel):
    """The body of ``POST /api/conditions/check``: any JSON (a wrong shape is an answer)."""

    condition: Any


class ConditionLine(BaseModel):
    """One true/false part of a condition: its place, readable text and whether it counts."""

    path: str
    text: str
    on: bool


class CheckError(BaseModel):
    """One mistake: ``path`` is the rule's place ("1.0"; "" for the whole condition)."""

    path: str
    message: str


class CheckResponse(BaseModel):
    """The answer of a condition check; mistakes are data here, the status is always 200."""

    ok: bool
    lines: list[ConditionLine]
    errors: list[CheckError]


class CatalogParameter(BaseModel):
    """One number of an indicator the user may set."""

    name: str
    type: str
    default: Any = None
    choices: list[str] | None = None


class CatalogIndicator(BaseModel):
    """One indicator the rule builder may offer."""

    name: str
    summary: str
    parameters: list[CatalogParameter]
    outputs: list[str]


class CatalogResponse(BaseModel):
    """Everything the rule builder's "+" picker may offer; all of it comes from the engine."""

    fields: list[str]
    indexes: list[str]
    index_fields: list[str]
    indicators: list[CatalogIndicator]
    window_stats: list[str]
    functions: list[str]
    math_ops: list[str]
    compare_ops: list[str]
    group_modes: list[str]


class SavedScan(BaseModel):
    """One scan of the strategy library: its entry condition, as a tree and as readable lines."""

    id: str
    name: str
    description: str
    condition: dict[str, Any]
    lines: list[ConditionLine]
    last_count: int | None
