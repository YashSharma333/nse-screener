import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useDebouncedValue } from '@/hooks/useDebouncedValue'
import { apiGet, apiPost } from './client'
import { ApiError } from './errors'
import type {
  AdminOverviewResponse,
  AuthUser,
  BacktestEquityResponse,
  BacktestJobResponse,
  BacktestListItem,
  BacktestRunResponse,
  BacktestTradesResponse,
  CatalogResponse,
  CheckResponse,
  HealthResponse,
  MetaResponse,
  SavedScan,
  StockResponse,
  UserScanResponse,
} from './types'

const FIVE_MINUTES = 5 * 60 * 1000
const ONE_MINUTE = 60 * 1000
const CHECK_DEBOUNCE_MS = 400

/** Polled so the page notices when the nightly job moves `data_date`. */
export function useHealth() {
  return useQuery({
    queryKey: ['health'],
    queryFn: ({ signal }) => apiGet<HealthResponse>('/api/health', { signal }),
    refetchInterval: ONE_MINUTE,
  })
}

/** Current signed-in Google account, or `null` when logged out (401 is treated as guest). */
export function useAuthMe() {
  return useQuery({
    queryKey: ['auth-me'],
    queryFn: async ({ signal }): Promise<AuthUser | null> => {
      try {
        return await apiGet<AuthUser>('/api/auth/me', { signal })
      } catch (error) {
        if (error instanceof ApiError && error.status === 401) return null
        throw error
      }
    },
    staleTime: FIVE_MINUTES,
    retry: false,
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

/** Private saved scans owned by the signed-in user (`GET /api/my-scans`). */
export function useMyScans(enabled: boolean) {
  return useQuery({
    queryKey: ['my-scans'],
    queryFn: ({ signal }) => apiGet<UserScanResponse[]>('/api/my-scans', { signal }),
    enabled,
    staleTime: ONE_MINUTE,
    retry: false,
  })
}

/** Owner-only admin overview (`GET /api/admin/overview`). */
export function useAdminOverview(enabled: boolean) {
  return useQuery({
    queryKey: ['admin-overview'],
    queryFn: ({ signal }) => apiGet<AdminOverviewResponse>('/api/admin/overview', { signal }),
    enabled,
    staleTime: 30_000,
    retry: false,
  })
}

/** The saved backtest runs, newest first (scoped to the user; owners can pass `showAll`). */
export function useBacktests(showAll = false) {
  const qs = showAll ? '?show_all=true' : ''
  return useQuery({
    queryKey: ['backtests', showAll],
    queryFn: ({ signal }) => apiGet<BacktestListItem[]>(`/api/backtests${qs}`, { signal }),
    staleTime: ONE_MINUTE,
  })
}

/** Queued and finished backtest jobs owned by the signed-in user (polls every 5 s while active). */
export function useBacktestJobs() {
  return useQuery({
    queryKey: ['backtest-jobs'],
    queryFn: ({ signal }) => apiGet<BacktestJobResponse[]>('/api/backtests/jobs', { signal }),
    staleTime: 10_000,
    refetchInterval: (query) => {
      const data = query.state.data
      if (!data) return false
      return data.some((j) => j.status === 'queued' || j.status === 'running') ? 5_000 : false
    },
    retry: false,
  })
}

/** One saved run: the strategy, the resolved cost rates, parameters, skips and the summary. */
export function useBacktest(runId: string) {
  return useQuery({
    queryKey: ['backtest', runId],
    queryFn: ({ signal }) =>
      apiGet<BacktestRunResponse>(`/api/backtests/${encodeURIComponent(runId)}`, { signal }),
    staleTime: FIVE_MINUTES,
    // A saved run never changes (its id names its inputs), and an unknown id will not appear.
    retry: false,
  })
}

export interface TradesQuery {
  limit: number
  offset: number
  sort: string
  descending: boolean
  /** One series code, or null for every series. */
  series: string | null
}

/** One page of a run's trades; the previous page stays on screen while the next one loads. */
export function useBacktestTrades(runId: string, q: TradesQuery) {
  const params = new URLSearchParams({
    limit: String(q.limit),
    offset: String(q.offset),
    sort: q.sort,
    descending: String(q.descending),
  })
  if (q.series !== null) params.set('series', q.series)
  return useQuery({
    queryKey: ['backtest-trades', runId, q.limit, q.offset, q.sort, q.descending, q.series],
    queryFn: ({ signal }) =>
      apiGet<BacktestTradesResponse>(
        `/api/backtests/${encodeURIComponent(runId)}/trades?${params.toString()}`,
        { signal },
      ),
    placeholderData: keepPreviousData,
    staleTime: FIVE_MINUTES,
    retry: false,
  })
}

/** A run's daily equity (parallel lists). */
export function useBacktestEquity(runId: string) {
  return useQuery({
    queryKey: ['backtest-equity', runId],
    queryFn: ({ signal }) =>
      apiGet<BacktestEquityResponse>(`/api/backtests/${encodeURIComponent(runId)}/equity`, {
        signal,
      }),
    staleTime: FIVE_MINUTES,
    retry: false,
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
  // Rapid edits send one request: the condition used lags the tree by CHECK_DEBOUNCE_MS.
  const lagged = useDebouncedValue(condition, CHECK_DEBOUNCE_MS)
  const query = useQuery({
    queryKey: ['check-lines', JSON.stringify(lagged)],
    queryFn: ({ signal }) =>
      apiPost<CheckResponse>('/api/conditions/check', { condition: lagged }, { signal }),
    staleTime: FIVE_MINUTES,
  })
  // `lagging`: an edit is waiting out the debounce, so `query` still answers for the older tree.
  return { ...query, lagging: !Object.is(lagged, condition) }
}

/** The newest 63 days of a stock for the hover chart: loaded once per symbol per session, no retry on 404. */
export function useStockPreview(symbol: string) {
  return useQuery({
    queryKey: ['stock-preview', symbol],
    queryFn: ({ signal }) =>
      apiGet<StockResponse>(`/api/stocks/${encodeURIComponent(symbol)}?days=63`, { signal }),
    staleTime: Infinity,
    gcTime: Infinity,
    retry: (count, error) => !(error instanceof ApiError && error.status === 404) && count < 1,
  })
}
