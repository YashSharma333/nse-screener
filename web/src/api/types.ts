import type { components } from './schema'

type Schemas = components['schemas']

export type ScanResponse = Schemas['ScanResponse']
export type ScanRow = Schemas['ScanRow']
export type HistoryResponse = Schemas['HistoryResponse']
export type HistoryRow = Schemas['HistoryRow']
export type SavedScan = Schemas['SavedScan']
export type CheckResponse = Schemas['CheckResponse']
export type CatalogResponse = Schemas['CatalogResponse']
export type StockResponse = Schemas['StockResponse']
export type ExplainResponse = Schemas['ExplainResponse']
export type ErrorResponse = Schemas['ErrorResponse']
export type HealthResponse = Schemas['HealthResponse']
export type MetaResponse = Schemas['MetaResponse']
export type BacktestListItem = Schemas['BacktestListItem']
export type BacktestRunResponse = Schemas['BacktestRunResponse']
export type BacktestStats = Schemas['BacktestStats']
export type BacktestParams = Schemas['BacktestParams']
export type BacktestTrade = Schemas['BacktestTrade']
export type BacktestTradesResponse = Schemas['BacktestTradesResponse']
export type BacktestEquityResponse = Schemas['BacktestEquityResponse']

export interface AuthUser {
  id: number
  email: string
  name: string
  avatar_url?: string | null
  role: string
}

export interface UserScanResponse {
  id: number
  name: string
  description: string
  condition: Record<string, unknown>
  series_default: string
  lines: { path: string; text: string; on: boolean }[]
  created_at: string
  updated_at: string
}

export interface UserScanImportResponse {
  imported: number
  skipped: number
}

export interface AdminUserItem {
  id: number
  email: string
  name: string
  role: string
  created_at: string
  last_login_at?: string | null
  scan_count: number
  job_count: number
}

export interface AdminOverviewResponse {
  total_users: number
  total_scans: number
  total_jobs: number
  users: AdminUserItem[]
}

export interface OverallMetrics {
  total_trades: number
  winning_trades: number
  losing_trades: number
  win_rate_pct: number
  total_net_pnl: number
  total_return_on_capital_pct: number
  expectancy_per_trade: number
  max_winning_streak: number
  max_losing_streak: number
  peak_pnl: number
  max_drawdown_rs: number
  max_drawdown_pct: number
}

export interface PerformanceAverages {
  avg_winner_pct: number
  avg_winner_rs: number
  avg_loser_pct: number
  avg_loser_rs: number
  payoff_ratio: number | null
  avg_realized_rr_winners: number
  avg_holding_days_all: number
  avg_holding_days_winners: number
  avg_holding_days_losers: number
  profit_factor: number | null
  avg_initial_risk_rs: number | null
  avg_initial_risk_pct: number | null
  expectancy_r: number
  avg_realized_r_winners: number
  avg_realized_r_losers: number
}

export type BacktestStatsWithMetrics = BacktestStats & {
  overall_metrics?: OverallMetrics | null
  performance_averages?: PerformanceAverages | null
}

export type BacktestTradeWithPartial = BacktestTrade & {
  initial_stop?: number | null
  partial_shares?: number
  partial_exit_date?: string | null
  partial_exit_price?: number | null
  partial_exit_reason?: string | null
  partial_pnl?: number
  remaining_pnl?: number | null
}

export interface BacktestJobCreateRequest {
  name: string
  strategy: Record<string, unknown>
  start?: string | null
  end?: string | null
  capital?: number | null
  series?: string[] | null
  include_stcg?: boolean
  include_dividends?: boolean
}

export interface BacktestJobResponse {
  id: number
  name: string
  status: string
  params: Record<string, unknown>
  run_id?: string | null
  error_message?: string | null
  created_at: string
  started_at?: string | null
  finished_at?: string | null
}

export interface PairTradingRequest {
  lookback_days?: number | null
  universe_size?: number | null
  min_abs_z?: number
  min_correlation?: number
  limit?: number | null
  symbol_a?: string | null
  symbol_b?: string | null
}

export interface PairTradingPair {
  symbol_a: string
  symbol_b: string
  observations: number
  ratio: number
  mean: number
  sd: number
  z_score: number
  return_correlation: number
  hedge_ratio: number
  half_life?: number | null
  adf_score?: number | null
}

export interface PairBandPoint {
  date: string
  ratio: number
  mean: number
  upper_2sd: number
  lower_2sd: number
  z_score: number
}

export interface PairTradingResponse {
  as_of: string | null
  universe_size: number
  pairs: PairTradingPair[]
  band_series?: PairBandPoint[] | null
}

export interface WatchlistResponse {
  symbols: string[]
}
