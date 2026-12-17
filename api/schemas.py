"""Response models of the API. They also feed the generated TypeScript types."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel


class ErrorResponse(BaseModel):
    """Every error answer of the API (404, 408, 422, 429, 500, 503): one readable sentence."""

    detail: str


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


class HistoryRequest(BaseModel):
    """The body of ``POST /api/history``: the rules, how many days, and which series to count."""

    condition: dict[str, Any]
    days: int | None = None
    series: list[str] | None = None


class HistoryRow(BaseModel):
    """One stock of the grid: the indexes (into ``days``) of the days it matched."""

    symbol: str
    series: str
    days_hit: list[int]


class HistoryResponse(BaseModel):
    """The stock-by-day grid. ``counts`` are true counts even when ``rows`` was cut."""

    data_date: str
    days: list[str]
    counts: list[int]
    rows: list[HistoryRow]
    total_stocks: int
    truncated: bool
    stocks_scanned: int
    seconds: float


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


class Bar(BaseModel):
    """One trading day of a stock."""

    date: str
    open: float | None
    high: float | None
    low: float | None
    close: float | None
    volume: float | None


class StockIndicators(BaseModel):
    """Lines to draw over the bars: one value per bar, ``None`` where not yet defined."""

    sma_50: list[float | None]
    sma_200: list[float | None]
    ema_20: list[float | None]


class StockFacts(BaseModel):
    """The newest values of a stock (same numbers as the old stock detail page)."""

    high_52w: float | None
    low_52w: float | None
    market_cap_crore: float | None
    avg_volume_20: float | None
    rsi_14: float | None
    change_1d: float | None


class StockResponse(BaseModel):
    """``GET /api/stocks/{symbol}``: bars oldest first, aligned indicator lines, facts."""

    symbol: str
    series: str
    bars: list[Bar]
    indicators: StockIndicators
    facts: StockFacts


class ExplainRequest(BaseModel):
    """The body of ``POST /api/explain``."""

    symbol: str
    condition: dict[str, Any]


class ExplainLine(BaseModel):
    """One rule judged on the stock's newest day; ``passed`` is None for a rule switched off."""

    path: str
    text: str
    on: bool
    passed: bool | None
    left: float | None
    right: float | None


class ExplainResponse(BaseModel):
    """``POST /api/explain``: one line per rule, in the order of ``/api/conditions/check``."""

    lines: list[ExplainLine]
