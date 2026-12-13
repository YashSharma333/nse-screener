import { useCallback, useEffect, useRef, useState } from 'react'
import { apiPost } from './client'
import { useQueryClient } from '@tanstack/react-query'
import { ApiError, GENERIC_MESSAGE, NETWORK_MESSAGE } from './errors'
import { useHealth } from './hooks'
import type { ScanResponse } from './types'
import type { Node } from '@/model/tree'

export const MAX_ATTEMPTS = 6
const DEFAULT_RETRY_SECONDS = 5
const MAX_RETRY_SECONDS = 60

/** Whole seconds in 1..60: 0 must not retry at once, a huge value would overflow setTimeout. */
function retryDelaySeconds(retryAfter: number | undefined): number {
  const x =
    retryAfter !== undefined && Number.isFinite(retryAfter) ? retryAfter : DEFAULT_RETRY_SECONDS
  return Math.min(MAX_RETRY_SECONDS, Math.max(1, Math.ceil(x)))
}

function toApiError(e: unknown): ApiError {
  if (e instanceof ApiError) return e
  // client.ts already turns a failed fetch into ApiError(0); a bare TypeError is the same thing.
  if (e instanceof TypeError) return new ApiError(0, NETWORK_MESSAGE)
  return new ApiError(0, GENERIC_MESSAGE)
}

export type ScanPhase = 'idle' | 'running' | 'waiting' | 'done' | 'error'

export interface ScanState {
  phase: ScanPhase
  elapsedSeconds: number
  /** POSTs made so far in this run (1 to MAX_ATTEMPTS). */
  attempt: number
  /**
   * The last good result. It is kept while a new scan runs (so the table does not
   * flash) and after an error; `phase` and `error` say what is happening now.
   */
  result?: ScanResponse
  error?: ApiError
  /** The day of `result`. */
  dataDate?: string
}

function isAbort(e: unknown): boolean {
  return e instanceof DOMException && e.name === 'AbortError'
}

/**
 * Runs POST /api/scan by hand (a mutation with its own retry, so no TanStack Query).
 * 429 waits Retry-After seconds (default 5) and retries, at most MAX_ATTEMPTS POSTs in all.
 */
export function useScan(): {
  run(condition: Node): void
  cancel(): void
  state: ScanState
  stale: boolean
} {
  const [phase, setPhase] = useState<ScanPhase>('idle')
  const [elapsedSeconds, setElapsed] = useState(0)
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState<ScanResponse | undefined>()
  const [error, setError] = useState<ApiError | undefined>()

  const queryClient = useQueryClient()
  const mounted = useRef(true)
  const busy = useRef(false)
  const controller = useRef<AbortController | null>(null)
  const retryTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const ticker = useRef<ReturnType<typeof setInterval> | null>(null)

  const stopAll = useCallback(() => {
    controller.current?.abort()
    controller.current = null
    if (retryTimer.current !== null) clearTimeout(retryTimer.current)
    retryTimer.current = null
    if (ticker.current !== null) clearInterval(ticker.current)
    ticker.current = null
    busy.current = false
  }, [])

  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
      stopAll()
    }
  }, [stopAll])

  const post = useCallback(
    async function attemptPost(condition: Node, n: number): Promise<void> {
      const ctrl = new AbortController()
      controller.current = ctrl
      setAttempt(n)
      setPhase('running')
      const finish = (next: ScanPhase, apply: () => void) => {
        if (ctrl.signal.aborted || !mounted.current) return
        stopAll()
        apply()
        setPhase(next)
      }
      try {
        const answer = await apiPost<ScanResponse>(
          '/api/scan',
          { condition },
          { signal: ctrl.signal },
        )
        finish('done', () => {
          setResult(answer)
          // A cached health answer may be 60 s old: refetch so it cannot flag a false stale.
          void queryClient.invalidateQueries({ queryKey: ['health'] })
        })
      } catch (e) {
        if (isAbort(e) || ctrl.signal.aborted || !mounted.current) return
        const err = toApiError(e)
        if (err.status === 429 && n < MAX_ATTEMPTS) {
          setPhase('waiting')
          const seconds = retryDelaySeconds(err.retryAfter)
          retryTimer.current = setTimeout(() => {
            retryTimer.current = null
            void attemptPost(condition, n + 1)
          }, seconds * 1000)
          return
        }
        const final =
          err.status === 429
            ? new ApiError(429, 'The server is still busy. Try again in a minute.')
            : err
        finish('error', () => {
          setError(final)
        })
      }
    },
    [stopAll, queryClient],
  )

  const run = useCallback(
    (condition: Node) => {
      // A run while one is in progress is ignored; the user can cancel first.
      if (busy.current) return
      busy.current = true
      setError(undefined)
      setElapsed(0)
      ticker.current = setInterval(() => {
        setElapsed((s) => s + 1)
      }, 1000)
      void post(condition, 1)
    },
    [post],
  )

  const cancel = useCallback(() => {
    if (!busy.current) return
    stopAll()
    setError(undefined)
    setPhase('idle')
  }, [stopAll])

  const health = useHealth()
  const dataDate = result?.day
  const current = health.data?.data_date
  // Never compare while health is loading or has no date.
  const stale =
    dataDate !== undefined && current !== undefined && current !== null && current !== dataDate

  return {
    run,
    cancel,
    stale,
    state: { phase, elapsedSeconds, attempt, result, error, dataDate },
  }
}
