import { useQuery } from '@tanstack/react-query'
import { apiGet, apiPost } from './client'
import { ApiError } from './errors'
import type {
  CatalogResponse,
  CheckResponse,
  HealthResponse,
  MetaResponse,
  SavedScan,
  StockResponse,
} from './types'

const FIVE_MINUTES = 5 * 60 * 1000
const ONE_MINUTE = 60 * 1000

/** Polled so the page notices when the nightly job moves `data_date`. */
export function useHealth() {
  return useQuery({
    queryKey: ['health'],
    queryFn: ({ signal }) => apiGet<HealthResponse>('/api/health', { signal }),
    refetchInterval: ONE_MINUTE,
  })
}

export function useMeta() {
  return useQuery({
    queryKey: ['meta'],
    queryFn: ({ signal }) => apiGet<MetaResponse>('/api/meta', { signal }),
    staleTime: FIVE_MINUTES,
  })
}

export function useScans() {
  return useQuery({
    queryKey: ['scans'],
    queryFn: ({ signal }) => apiGet<SavedScan[]>('/api/scans', { signal }),
    staleTime: FIVE_MINUTES,
  })
}

export function useCatalog() {
  return useQuery({
    queryKey: ['catalog'],
    queryFn: ({ signal }) => apiGet<CatalogResponse>('/api/catalog', { signal }),
    staleTime: FIVE_MINUTES,
  })
}

/** The plain-English rule lines of a condition (POST /api/conditions/check). Callers gate the request by mounting the component that calls this. */
export function useCheckLines(condition: unknown) {
  return useQuery({
    queryKey: ['check-lines', JSON.stringify(condition)],
    queryFn: ({ signal }) =>
      apiPost<CheckResponse>('/api/conditions/check', { condition }, { signal }),
    staleTime: FIVE_MINUTES,
  })
}

/** The newest 63 days of a stock for the hover chart: loaded once per symbol per session, no retry on 404. */
export function useStockPreview(symbol: string) {
  return useQuery({
    queryKey: ['stock-preview', symbol],
    queryFn: ({ signal }) =>
      apiGet<StockResponse>(`/api/stocks/${encodeURIComponent(symbol)}?days=63`, { signal }),
    staleTime: Infinity,
    retry: (count, error) => !(error instanceof ApiError && error.status === 404) && count < 1,
  })
}
