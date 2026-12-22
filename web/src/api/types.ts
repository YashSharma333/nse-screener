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

export interface UserScanImportResponse {
  imported: number
  skipped: number
}
