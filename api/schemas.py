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
