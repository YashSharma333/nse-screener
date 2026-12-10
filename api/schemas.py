"""Response models of the API. They also feed the generated TypeScript types."""

from __future__ import annotations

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
