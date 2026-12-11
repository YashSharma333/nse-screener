import { act, renderHook } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { useScan } from './useScan'
import { GENERIC_MESSAGE } from './errors'
import type { ScanResponse } from './types'
import { cmp } from '@/model/fixtures'

const RESULT: ScanResponse = {
  day: '2026-12-10',
  part_counts: {},
  rows: [],
  seconds: 0.1,
  series_stocks: {},
  stocks_scanned: 0,
  value_columns: [],
}

function json(status: number, body: unknown, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  })
}

type ScanCall = { signal: AbortSignal | null | undefined }
let scanCalls: ScanCall[]
let scanAnswers: Array<() => Promise<Response>>
let healthDate: string | null

function installFetch() {
  scanCalls = []
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string, init?: RequestInit) => {
      if (url === '/api/health') {
        return Promise.resolve(json(200, { ok: true, stale: false, data_date: healthDate }))
      }
      scanCalls.push({ signal: init?.signal })
      const next = scanAnswers[Math.min(scanCalls.length - 1, scanAnswers.length - 1)]
      return next ? next() : Promise.reject(new Error('no answer'))
    }),
  )
}

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>
}

const busy = (retryAfter?: string) => () =>
  Promise.resolve(
    json(429, { detail: 'busy' }, retryAfter === undefined ? {} : { 'Retry-After': retryAfter }),
  )
const ok = () => Promise.resolve(json(200, RESULT))

async function flush() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0)
  })
}
async function advance(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

beforeEach(() => {
  vi.useFakeTimers()
  healthDate = '2026-12-10'
  scanAnswers = [ok]
  installFetch()
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('useScan', () => {
  it('ends done with the result on a 200', async () => {
    const { result } = renderHook(() => useScan(), { wrapper })
    expect(result.current.state.phase).toBe('idle')
    act(() => {
      result.current.run(cmp(1))
    })
    expect(result.current.state.phase).toBe('running')
    await flush()
    expect(result.current.state.phase).toBe('done')
    expect(result.current.state.result).toEqual(RESULT)
    expect(result.current.state.dataDate).toBe('2026-12-10')
    expect(result.current.state.attempt).toBe(1)
  })

  it('waits the Retry-After seconds after each 429 and then succeeds', async () => {
    scanAnswers = [busy('2'), busy('3'), ok]
    const { result } = renderHook(() => useScan(), { wrapper })
    act(() => {
      result.current.run(cmp(1))
    })
    await flush()
    expect(result.current.state.phase).toBe('waiting')
    expect(scanCalls).toHaveLength(1)
    await advance(1999)
    expect(scanCalls).toHaveLength(1)
    await advance(1)
    expect(scanCalls).toHaveLength(2)
    await advance(3000)
    expect(scanCalls).toHaveLength(3)
    expect(result.current.state.phase).toBe('done')
    expect(result.current.state.attempt).toBe(3)
  })

  it('defaults to 5 seconds without a Retry-After header', async () => {
    scanAnswers = [busy(), ok]
    const { result } = renderHook(() => useScan(), { wrapper })
    act(() => {
      result.current.run(cmp(1))
    })
    await flush()
    await advance(4999)
    expect(scanCalls).toHaveLength(1)
    await advance(1)
    expect(scanCalls).toHaveLength(2)
  })

  it('gives up after 6 POSTs of 429', async () => {
    scanAnswers = [busy('1')]
    const { result } = renderHook(() => useScan(), { wrapper })
    act(() => {
      result.current.run(cmp(1))
    })
    await advance(10_000)
    expect(scanCalls).toHaveLength(6)
    expect(result.current.state.phase).toBe('error')
    expect(result.current.state.error?.detail).toContain('still busy')
    await advance(10_000)
    expect(scanCalls).toHaveLength(6)
  })

  it('cancel aborts the request and returns to idle without an error', async () => {
    scanAnswers = [
      () => new Promise<Response>(() => undefined), // never answers
    ]
    const { result } = renderHook(() => useScan(), { wrapper })
    act(() => {
      result.current.run(cmp(1))
    })
    await flush()
    act(() => {
      result.current.cancel()
    })
    expect(scanCalls[0]?.signal?.aborted).toBe(true)
    expect(result.current.state.phase).toBe('idle')
    expect(result.current.state.error).toBeUndefined()
  })

  it('cancel while waiting clears the retry timer', async () => {
    scanAnswers = [busy('2'), ok]
    const { result } = renderHook(() => useScan(), { wrapper })
    act(() => {
      result.current.run(cmp(1))
    })
    await flush()
    act(() => {
      result.current.cancel()
    })
    await advance(5000)
    expect(scanCalls).toHaveLength(1)
    expect(result.current.state.phase).toBe('idle')
  })

  it('shows the 422 detail verbatim', async () => {
    scanAnswers = [() => Promise.resolve(json(422, { detail: 'Every rule is switched off' }))]
    const { result } = renderHook(() => useScan(), { wrapper })
    act(() => {
      result.current.run(cmp(1))
    })
    await flush()
    expect(result.current.state.phase).toBe('error')
    expect(result.current.state.error?.detail).toBe('Every rule is switched off')
  })

  it('ends in error on a network failure', async () => {
    scanAnswers = [() => Promise.reject(new TypeError('failed'))]
    const { result } = renderHook(() => useScan(), { wrapper })
    act(() => {
      result.current.run(cmp(1))
    })
    await flush()
    expect(result.current.state.phase).toBe('error')
    expect(result.current.state.error?.status).toBe(0)
  })

  it('counts elapsed seconds and stops when done', async () => {
    scanAnswers = [
      () =>
        new Promise<Response>((r) =>
          setTimeout(() => {
            r(json(200, RESULT))
          }, 3500),
        ),
    ]
    const { result } = renderHook(() => useScan(), { wrapper })
    act(() => {
      result.current.run(cmp(1))
    })
    await advance(3000)
    expect(result.current.state.elapsedSeconds).toBe(3)
    await advance(600)
    expect(result.current.state.phase).toBe('done')
    const at = result.current.state.elapsedSeconds
    await advance(3000)
    expect(result.current.state.elapsedSeconds).toBe(at)
  })

  it('ignores run while a scan is running', async () => {
    scanAnswers = [() => new Promise<Response>(() => undefined)]
    const { result } = renderHook(() => useScan(), { wrapper })
    act(() => {
      result.current.run(cmp(1))
    })
    act(() => {
      result.current.run(cmp(2))
    })
    await flush()
    expect(scanCalls).toHaveLength(1)
  })

  it('is stale when health reports a different data date than the result', async () => {
    const { result } = renderHook(() => useScan(), { wrapper })
    act(() => {
      result.current.run(cmp(1))
    })
    await flush()
    expect(result.current.stale).toBe(false)
    healthDate = '2026-12-11'
    await act(async () => {
      await vi.advanceTimersByTimeAsync(61_000)
    })
    expect(result.current.stale).toBe(true)
  })

  it('does not call it stale when health has no data date', async () => {
    healthDate = null
    const { result } = renderHook(() => useScan(), { wrapper })
    act(() => {
      result.current.run(cmp(1))
    })
    await flush()
    expect(result.current.stale).toBe(false)
  })

  it('aborts on unmount', async () => {
    scanAnswers = [() => new Promise<Response>(() => undefined)]
    const { result, unmount } = renderHook(() => useScan(), { wrapper })
    act(() => {
      result.current.run(cmp(1))
    })
    await flush()
    unmount()
    expect(scanCalls[0]?.signal?.aborted).toBe(true)
  })

  it.each([
    ['0', 1000],
    ['99999999999', 60_000],
    ['0.2', 1000],
    ['2.1', 3000],
  ])('clamps Retry-After %s to %i ms', async (header, ms) => {
    scanAnswers = [busy(header), ok]
    const { result } = renderHook(() => useScan(), { wrapper })
    act(() => { result.current.run(cmp(1)); })
    await flush()
    await advance(ms - 1)
    expect(scanCalls).toHaveLength(1)
    await advance(1)
    expect(scanCalls).toHaveLength(2)
  })

  it('uses 5 seconds when the ApiError has a NaN retryAfter', async () => {
    scanAnswers = [busy('abc'), ok]
    const { result } = renderHook(() => useScan(), { wrapper })
    act(() => { result.current.run(cmp(1)); })
    await flush()
    await advance(4999)
    expect(scanCalls).toHaveLength(1)
    await advance(1)
    expect(scanCalls).toHaveLength(2)
  })

  it('shows the generic message for an unexpected non-network error', async () => {
    scanAnswers = [() => Promise.resolve(new Response('not json', { status: 200 }))]
    const { result } = renderHook(() => useScan(), { wrapper })
    act(() => { result.current.run(cmp(1)); })
    await flush()
    expect(result.current.state.phase).toBe('error')
    expect(result.current.state.error?.detail).toBe(GENERIC_MESSAGE)
  })

  it('is not stale when health refetches to the result day after a run', async () => {
    healthDate = '2026-12-09'
    const { result } = renderHook(() => useScan(), { wrapper })
    await flush()
    healthDate = '2026-12-10'
    act(() => { result.current.run(cmp(1)); })
    await flush()
    await flush()
    expect(result.current.state.phase).toBe('done')
    expect(result.current.stale).toBe(false)
  })

  it('ignores a late answer of a cancelled run', async () => {
    let resolveFirst: (r: Response) => void = () => undefined
    const later = { ...RESULT, day: '2026-12-09' }
    scanAnswers = [
      () => new Promise<Response>((r) => (resolveFirst = r)),
      () => Promise.resolve(json(200, RESULT)),
    ]
    const { result } = renderHook(() => useScan(), { wrapper })
    act(() => { result.current.run(cmp(1)); })
    await flush()
    act(() => { result.current.cancel(); })
    act(() => { result.current.run(cmp(2)); })
    await flush()
    expect(result.current.state.result).toEqual(RESULT)
    resolveFirst(json(200, later))
    await flush()
    expect(result.current.state.result).toEqual(RESULT)
    expect(result.current.state.phase).toBe('done')
  })
})
