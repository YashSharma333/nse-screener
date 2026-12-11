import { QueryClient } from '@tanstack/react-query'
import { ApiError } from './errors'

/** Answers that will not change on a second try: unknown thing, bad input, busy or no data. */
const FINAL_STATUSES = new Set([404, 408, 422, 429, 503])

/** Retry a failed query once, and never when the server's answer is final. */
export function shouldRetry(failureCount: number, error: Error): boolean {
  if (error instanceof ApiError && FINAL_STATUSES.has(error.status)) return false
  return failureCount < 1
}

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: { queries: { retry: shouldRetry, retryDelay: 500 } },
  })
}
