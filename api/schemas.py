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


class BacktestParams(BaseModel):
    """What a backtest run was asked: period, money, series (``None`` = every series), tax."""

    start: str
    end: str
    capital: float
    series: list[str] | None
    include_stcg: bool
    include_dividends: bool = True


class BacktestStats(BaseModel):
    """The summary numbers of a run, including optional Phase 7A 27-metric dicts."""

    trades: int
    wins: int
    win_rate: float
    gross_pnl: float
    costs: float
    dividends: float
    net_pnl: float
    price_return_pct: float
    total_return_pct: float
    max_drawdown_pct: float
    avg_r: float
    avg_days_held: float
    final_equity: float
    overall_metrics: dict[str, Any] | None = None
    performance_averages: dict[str, Any] | None = None


class BacktestListItem(BaseModel):
    """One saved run in the list: light, without the strategy and the rates."""

    run_id: str
    strategy_name: str
    strategy_id: str
    params: BacktestParams
    data_date: str
    survivorship_biased: bool
    signals: int
    summary: BacktestStats
    started_at: str


class BacktestRunResponse(BacktestListItem):
    """A whole saved run record: also the strategy, the resolved cost rates and the skips."""

    spec: dict[str, Any]
    cost_rates: dict[str, Any]
    spec_hash: str
    prices_token: str
    code_version: str
    indicators_schema_version: int
    skipped: dict[str, int]
    dividends_unparsed: int
    dividends_ignored: int
    dividends_absorbed: int = 0
    seconds: float


class BacktestTrade(BaseModel):
    """One trade taken. Dates are ISO strings."""

    symbol: str
    series: str
    entry_date: str
    exit_date: str
    shares: int
    entry_price: float
    exit_price: float
    exit_reason: str
    gross_pnl: float
    costs: float
    entry_costs: float
    dividends: float
    net_pnl: float
    r_multiple: float
    days_held: int
    initial_stop: float | None = None
    partial_shares: int = 0
    partial_exit_date: str | None = None
    partial_exit_price: float | None = None
    partial_exit_reason: str | None = None
    partial_pnl: float = 0.0
    remaining_pnl: float | None = None


class BacktestJobCreateRequest(BaseModel):
    """Body of ``POST /api/backtests/jobs``."""

    name: str
    strategy: dict[str, Any]
    start: str | None = None
    end: str | None = None
    capital: float | None = None
    series: list[str] | None = None
    include_stcg: bool = False
    include_dividends: bool = True


class BacktestJobResponse(BaseModel):
    """One queued or completed backtest job owned by the signed-in user."""

    id: int
    name: str
    status: str
    params: dict[str, Any]
    run_id: str | None = None
    error_message: str | None = None
    created_at: str
    started_at: str | None = None
    finished_at: str | None = None


class BacktestTradesResponse(BaseModel):
    """A page of trades and how many there are in all (after the series filter)."""

    total: int
    limit: int
    offset: int
    trades: list[BacktestTrade]


class BacktestEquityResponse(BaseModel):
    """The daily equity of a run as parallel lists (one entry per trading day)."""

    dates: list[str]
    equity: list[float]
    cash: list[float]
    open_positions: list[int]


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


class StockSearchResponse(BaseModel):
    """``GET /api/stocks/search``: matching NSE symbols (prefix matches first)."""

    query: str
    symbols: list[str]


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


class AuthUserResponse(BaseModel):
    """Signed-in user profile returned by ``GET /api/auth/me``."""

    id: int
    email: str
    name: str
    avatar_url: str | None = None
    role: str


class EmailRegisterRequest(BaseModel):
    """Body of ``POST /api/auth/register``."""

    email: str
    password: str
    name: str = ""


class EmailLoginRequest(BaseModel):
    """Body of ``POST /api/auth/login``."""

    email: str
    password: str


class AdminUserItem(BaseModel):
    """One user row in the owner-only admin overview."""

    id: int
    email: str
    name: str
    role: str
    created_at: str
    last_login_at: str | None = None
    scan_count: int
    job_count: int


class AdminOverviewResponse(BaseModel):
    """Owner-only overview returned by ``GET /api/admin/overview``."""

    total_users: int
    total_scans: int
    total_jobs: int
    users: list[AdminUserItem]


class UserScanResponse(BaseModel):
    """A private saved scan owned by the signed-in user."""

    id: int
    name: str
    description: str
    condition: dict[str, Any]
    series_default: str
    lines: list[ConditionLine]
    created_at: str
    updated_at: str


class UserScanCreateRequest(BaseModel):
    """Body of ``POST /api/scans``."""

    name: str
    description: str = ""
    condition: dict[str, Any]
    series_default: str = "EQ"


class UserScanUpdateRequest(BaseModel):
    """Body of ``PATCH /api/scans/{scan_id}``."""

    name: str | None = None
    description: str | None = None
    condition: dict[str, Any] | None = None
    series_default: str | None = None


class UserScanImportItem(BaseModel):
    """One browser-local scan submitted to ``POST /api/scans/import``."""

    source_key: str | None = None
    name: str
    description: str = ""
    condition: dict[str, Any]
    series_default: str = "EQ"


class UserScanImportRequest(BaseModel):
    """Body of ``POST /api/scans/import``."""

    scans: list[UserScanImportItem]


class UserScanImportResponse(BaseModel):
    """Counts returned by ``POST /api/scans/import``."""

    imported: int
    skipped: int


class PairTradingRequest(BaseModel):
    """Body of ``POST /api/pair-trading``."""

    lookback_days: int | None = None
    universe_size: int | None = None
    min_abs_z: float = 0.0
    min_correlation: float = 0.5
    limit: int | None = None
    symbol_a: str | None = None
    symbol_b: str | None = None


class PairTradingPair(BaseModel):
    """Summary statistics for one aligned EQ pair."""

    symbol_a: str
    symbol_b: str
    observations: int
    ratio: float
    mean: float
    sd: float
    z_score: float
    return_correlation: float
    hedge_ratio: float
    half_life: float | None = None
    adf_score: float | None = None


class PairBandPointResponse(BaseModel):
    """One day of a pair's ratio and ±2 SD band chart."""

    date: str
    ratio: float
    mean: float
    upper_2sd: float
    lower_2sd: float
    z_score: float


class PairTradingResponse(BaseModel):
    """Response of ``POST /api/pair-trading``."""

    as_of: str | None
    universe_size: int
    pairs: list[PairTradingPair]
    band_series: list[PairBandPointResponse] | None = None
