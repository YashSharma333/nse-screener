import { useQuery } from '@tanstack/react-query'
import type { Node } from '@/model/tree'
import { apiGet, apiPost } from './client'
import { ApiError } from './errors'
import type { ExplainResponse, StockResponse } from './types'

const FIVE_MINUTES = 5 * 60 * 1000
/** The most days the API serves (`API_HISTORY_DAYS_MAX`); the "All" range button asks for this. */
export const HISTORY_DAYS_MAX = 2600

// The API's own rule (api/stocks.py clean_symbol): trimmed, upper-cased, 1 to 20 of A-Z 0-9 & _ -.
const SYMBOL = /^[A-Z0-9&_-]{1,20}$/

/** True when the text may be sent as a symbol. A symbol from the URL is untrusted. */
export function isValidSymbol(text: string): boolean {
  return SYMBOL.test(text.trim().toUpperCase())
}

/** A 4xx answer (404 unknown symbol, 422 odd input) will not change: no retry. Network and 5xx errors retry once. */
function noRetryOn404(count: number, error: unknown): boolean {
  const clientError = error instanceof ApiError && error.status >= 400 && error.status < 500
  return !clientError && count < 1
}

/** Bars, indicator lines and facts of one stock (GET /api/stocks/{symbol}); nothing is sent for an invalid symbol. */
export function useStock(symbol: string, days: number, enabled = true) {
  return useQuery({
    queryKey: ['stock', symbol, days],
    queryFn: ({ signal }) =>
      apiGet<StockResponse>(`/api/stocks/${encodeURIComponent(symbol)}?days=${String(days)}`, {
        signal,
      }),
    enabled: enabled && isValidSymbol(symbol),
    // Another range of the same stock keeps the old chart on screen while it loads.
    placeholderData: (previous, previousQuery) =>
      previousQuery?.queryKey[1] === symbol ? previous : undefined,
    staleTime: FIVE_MINUTES,
    retry: noRetryOn404,
  })
}

/** Each rule of `condition` judged on the stock's newest day (POST /api/explain); `enabled` is true while the drawer is open. */
export function useExplain(symbol: string, condition: Node | null, enabled: boolean) {
  return useQuery({
    queryKey: ['explain', symbol, JSON.stringify(condition)],
    queryFn: ({ signal }) =>
      apiPost<ExplainResponse>('/api/explain', { symbol, condition }, { signal }),
    enabled: enabled && condition !== null && isValidSymbol(symbol),
    staleTime: FIVE_MINUTES,
    retry: noRetryOn404,
  })
}
