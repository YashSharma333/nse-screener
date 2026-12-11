import { useQuery } from '@tanstack/react-query'
import { apiGet, apiPost } from './client'
import type {
  CatalogResponse,
  CheckResponse,
  HealthResponse,
  MetaResponse,
  SavedScan,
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

/** The plain-English rule lines of a condition (POST /api/conditions/check); runs only when `enabled`. */
// Callers gate the request by mounting the component that calls this; `enabled` is kept as a switch.
export function useCheckLines(condition: unknown, enabled: boolean) {
  return useQuery({
    queryKey: ['check-lines', JSON.stringify(condition)],
    queryFn: ({ signal }) =>
      apiPost<CheckResponse>('/api/conditions/check', { condition }, { signal }),
    enabled,
    staleTime: FIVE_MINUTES,
  })
}
