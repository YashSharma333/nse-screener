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
