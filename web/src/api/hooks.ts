import { useQuery } from '@tanstack/react-query'
import { apiGet } from './client'
import type { CatalogResponse, HealthResponse, MetaResponse, SavedScan } from './types'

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
