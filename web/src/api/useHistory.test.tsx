import { act, renderHook } from '@testing-library/react'
import type { ReactNode } from 'react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MAX_ATTEMPTS } from './useScan'
import { useHistory } from './useHistory'
import { NETWORK_MESSAGE } from './errors'
import type { HistoryResponse } from './types'
import { cmp } from '@/model/fixtures'

const RESULT: HistoryResponse = {
  data_date: '2026-12-16',
  days: ['2026-12-15', '2026-12-16'],
  counts: [1, 1],
  rows: [{ symbol: 'AAA', series: 'EQ', days_hit: [0, 1] }],
  total_stocks: 1,
  truncated: false,
  stocks_scanned: 3,
  seconds: 0.2,
}

function json(status: number, body: unknown, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  })
}

type Call = { url: string; body: unknown; signal: AbortSignal | null | undefined }
let calls: Call[]
let answers: Array<() => Promise<Response>>

function installFetch() {
  calls = []
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string, init?: RequestInit) => {
      if (url === '/api/health') {
        return Promise.resolve(json(200, { ok: true, stale: false, data_date: '2026-12-16' }))
      }
      calls.push({
        url,
        body: typeof init?.body === 'string' ? JSON.parse(init.body) : undefined,
        signal: init?.signal,
      })
      const next = answers[Math.min(calls.length - 1, answers.length - 1)]
      return next ? next() : Promise.reject(new Error('no answer'))
    }),
  )
}

function wrapper({ children }: { children: ReactNode }) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>
}

const ok = () => Promise.resolve(json(200, RESULT))
const busy = (retryAfter?: string) => () =>
  Promise.resolve(
    json(429, { detail: 'busy' }, retryAfter === undefined ? {} : { 'Retry-After': retryAfter }),
  )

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
  answers = [ok]
  installFetch()
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('useHistory', () => {
  it('posts the condition, the day count and the series to /api/history', async () => {
    const { result } = renderHook(() => useHistory(), { wrapper })
    expect(result.current.state.phase).toBe('idle')
    act(() => {
      result.current.run(cmp(1), 20, ['EQ', 'BE'])
    })
    expect(result.current.state.phase).toBe('running')
    await flush()
    expect(result.current.state.phase).toBe('done')
    expect(result.current.state.result).toEqual(RESULT)
    expect(calls).toHaveLength(1)
    expect(calls[0]?.url).toBe('/api/history')
    expect(calls[0]?.body).toEqual({ condition: cmp(1), days: 20, series: ['EQ', 'BE'] })
  })

  it('sends series null when every series is wanted', async () => {
    const { result } = renderHook(() => useHistory(), { wrapper })
    act(() => {
      result.current.run(cmp(1), 10, null)
    })
    await flush()
    expect(calls[0]?.body).toEqual({ condition: cmp(1), days: 10, series: null })
  })

  it('keeps the last result while a new run is going', async () => {
    const { result } = renderHook(() => useHistory(), { wrapper })
    act(() => {
      result.current.run(cmp(1), 20, null)
    })
    await flush()
    let release: (r: Response) => void = () => undefined
    answers = [() => new Promise<Response>((resolve) => (release = resolve))]
    act(() => {
      result.current.run(cmp(2), 20, null)
    })
    expect(result.current.state.phase).toBe('running')
    expect(result.current.state.result).toEqual(RESULT)
    await act(async () => {
      release(json(200, { ...RESULT, total_stocks: 7 }))
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(result.current.state.result?.total_stocks).toBe(7)
  })

  it('waits Retry-After seconds after a 429, then succeeds', async () => {
    answers = [busy('3'), ok]
    const { result } = renderHook(() => useHistory(), { wrapper })
    act(() => {
      result.current.run(cmp(1), 20, null)
    })
    await flush()
    expect(result.current.state.phase).toBe('waiting')
    await advance(2900)
    expect(calls).toHaveLength(1)
    await advance(200)
    expect(calls).toHaveLength(2)
    expect(result.current.state.phase).toBe('done')
  })

  it('stops after the last attempt with the busy message', async () => {
    answers = [busy('1')]
    const { result } = renderHook(() => useHistory(), { wrapper })
    act(() => {
      result.current.run(cmp(1), 20, null)
    })
    for (let i = 0; i < MAX_ATTEMPTS; i += 1) await advance(1000)
    expect(calls).toHaveLength(MAX_ATTEMPTS)
    expect(result.current.state.phase).toBe('error')
    expect(result.current.state.error?.message).toMatch(/still busy/)
  })

  it('cancel aborts the request and returns to idle without an error', async () => {
    answers = [() => new Promise<Response>(() => undefined)]
    const { result } = renderHook(() => useHistory(), { wrapper })
    act(() => {
      result.current.run(cmp(1), 20, null)
    })
    await flush()
    act(() => {
      result.current.cancel()
    })
    expect(calls[0]?.signal?.aborted).toBe(true)
    expect(result.current.state.phase).toBe('idle')
    expect(result.current.state.error).toBeUndefined()
  })

  it('shows the 408 time-limit sentence', async () => {
    answers = [() => Promise.resolve(json(408, { detail: 'This scan was stopped after 60 s.' }))]
    const { result } = renderHook(() => useHistory(), { wrapper })
    act(() => {
      result.current.run(cmp(1), 120, null)
    })
    await flush()
    expect(result.current.state.phase).toBe('error')
    expect(result.current.state.error?.message).toBe('This scan was stopped after 60 s.')
  })

  it('shows the network message when the request fails', async () => {
    answers = [() => Promise.reject(new TypeError('Failed to fetch'))]
    const { result } = renderHook(() => useHistory(), { wrapper })
    act(() => {
      result.current.run(cmp(1), 20, null)
    })
    await flush()
    expect(result.current.state.phase).toBe('error')
    expect(result.current.state.error?.message).toBe(NETWORK_MESSAGE)
  })
})
