import { useCallback, useEffect, useRef, useState } from 'react'
import { apiPost } from './client'
import { ApiError, GENERIC_MESSAGE, NETWORK_MESSAGE } from './errors'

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

export interface RetryingPostState<Result> {
  phase: ScanPhase
  elapsedSeconds: number
  /** POSTs made so far in this run (1 to MAX_ATTEMPTS). */
  attempt: number
  /**
   * The last good result. It is kept while a new run goes on (so the screen does not
   * flash) and after an error; `phase` and `error` say what is happening now.
   */
  result?: Result
  error?: ApiError
}

function isAbort(e: unknown): boolean {
  return e instanceof DOMException && e.name === 'AbortError'
}

interface Options<Arg, Result> {
  path: string
  body: (arg: Arg) => unknown
  /** Called once with a good answer (the scan refreshes its health answer here). */
  onDone?: (answer: Result) => void
}

/**
 * Runs one POST by hand (a mutation with its own retry, so no TanStack Query).
 * 429 waits Retry-After seconds (default 5) and retries, at most MAX_ATTEMPTS POSTs in all.
 * Shared by the scan and the history.
 */
export function useRetryingPost<Arg, Result>(
  options: Options<Arg, Result>,
): {
  run: (arg: Arg) => void
  cancel: () => void
  state: RetryingPostState<Result>
} {
  const [phase, setPhase] = useState<ScanPhase>('idle')
  const [elapsedSeconds, setElapsed] = useState(0)
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState<Result | undefined>()
  const [error, setError] = useState<ApiError | undefined>()

  const mounted = useRef(true)
  const busy = useRef(false)
  const controller = useRef<AbortController | null>(null)
  const retryTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const ticker = useRef<ReturnType<typeof setInterval> | null>(null)
  // The options may be new objects on every render; the callbacks below read the latest.
  const latest = useRef(options)
  latest.current = options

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
    async function attemptPost(arg: Arg, n: number): Promise<void> {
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
        const answer = await apiPost<Result>(latest.current.path, latest.current.body(arg), {
          signal: ctrl.signal,
        })
        finish('done', () => {
          setResult(answer)
          latest.current.onDone?.(answer)
        })
      } catch (e) {
        if (isAbort(e) || ctrl.signal.aborted || !mounted.current) return
        const err = toApiError(e)
        if (err.status === 429 && n < MAX_ATTEMPTS) {
          setPhase('waiting')
          const seconds = retryDelaySeconds(err.retryAfter)
          retryTimer.current = setTimeout(() => {
            retryTimer.current = null
            void attemptPost(arg, n + 1)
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
    [stopAll],
  )

  const run = useCallback(
    (arg: Arg) => {
      // A run while one is in progress is ignored; the user can cancel first.
      if (busy.current) return
      busy.current = true
      setError(undefined)
      setElapsed(0)
      ticker.current = setInterval(() => {
        setElapsed((s) => s + 1)
      }, 1000)
      void post(arg, 1)
    },
    [post],
  )

  const cancel = useCallback(() => {
    if (!busy.current) return
    stopAll()
    setError(undefined)
    setPhase('idle')
  }, [stopAll])

  return { run, cancel, state: { phase, elapsedSeconds, attempt, result, error } }
}
