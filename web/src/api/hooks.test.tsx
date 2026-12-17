import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, renderHook } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, vi } from 'vitest'
import {
  useBacktest,
  useBacktestEquity,
  useBacktests,
  useBacktestTrades,
  useCheckLines,
} from './hooks'

function wrapper() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  )
}

const fetchMock = vi.fn()
beforeEach(() => {
  vi.useFakeTimers()
  fetchMock.mockReset()
  fetchMock.mockImplementation(() =>
    Promise.resolve(
      new Response(JSON.stringify({ ok: true, errors: [], lines: [] }), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      }),
    ),
  )
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

describe('useCheckLines', () => {
  it('asks at once for the first condition (no wait on page load)', async () => {
    renderHook(() => useCheckLines({ n: 1 }), { wrapper: wrapper() })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(fetchMock).toHaveBeenCalledTimes(1)
  })
  it('three quick edits send one request, 400 ms after the last', async () => {
    const { rerender } = renderHook(({ c }) => useCheckLines(c), {
      wrapper: wrapper(),
      initialProps: { c: { n: 1 } },
    })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(fetchMock).toHaveBeenCalledTimes(1)
    rerender({ c: { n: 2 } })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(100)
    })
    rerender({ c: { n: 3 } })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(100)
    })
    rerender({ c: { n: 4 } })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(399)
    })
    expect(fetchMock).toHaveBeenCalledTimes(1)
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1)
    })
    expect(fetchMock).toHaveBeenCalledTimes(2)
    const body = JSON.parse((fetchMock.mock.calls[1]?.[1] as { body: string }).body) as {
      condition: { n: number }
    }
    expect(body.condition.n).toBe(4)
  })
})

describe('the backtest hooks', () => {
  it('useBacktests asks for the list', async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(
        new Response('[]', { status: 200, headers: { 'content-type': 'application/json' } }),
      ),
    )
    renderHook(() => useBacktests(), { wrapper: wrapper() })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(String(fetchMock.mock.calls[0]?.[0])).toBe('/api/backtests')
  })
  it('useBacktest asks for one run by its id, once, and does not retry a 404', async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(
        new Response(JSON.stringify({ detail: 'Unknown backtest run' }), {
          status: 404,
          headers: { 'content-type': 'application/json' },
        }),
      ),
    )
    const { result } = renderHook(() => useBacktest('abcdef123456'), { wrapper: wrapper() })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000)
    })
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(String(fetchMock.mock.calls[0]?.[0])).toBe('/api/backtests/abcdef123456')
    expect(result.current.isError).toBe(true)
  })
  it('useBacktestTrades puts the page, sort and series in the query', async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(
        new Response(JSON.stringify({ total: 0, limit: 50, offset: 100, trades: [] }), {
          status: 200,
          headers: { 'content-type': 'application/json' },
        }),
      ),
    )
    renderHook(
      () =>
        useBacktestTrades('abcdef123456', {
          limit: 50,
          offset: 100,
          sort: 'net_pnl',
          descending: true,
          series: 'SM',
        }),
      { wrapper: wrapper() },
    )
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(String(fetchMock.mock.calls[0]?.[0])).toBe(
      '/api/backtests/abcdef123456/trades?limit=50&offset=100&sort=net_pnl&descending=true&series=SM',
    )
  })
  it('useBacktestTrades leaves series out when every series is wanted', async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(
        new Response(JSON.stringify({ total: 0, limit: 50, offset: 0, trades: [] }), {
          status: 200,
          headers: { 'content-type': 'application/json' },
        }),
      ),
    )
    renderHook(
      () =>
        useBacktestTrades('abcdef123456', {
          limit: 50,
          offset: 0,
          sort: 'entry_date',
          descending: false,
          series: null,
        }),
      { wrapper: wrapper() },
    )
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(String(fetchMock.mock.calls[0]?.[0])).toBe(
      '/api/backtests/abcdef123456/trades?limit=50&offset=0&sort=entry_date&descending=false',
    )
  })
  it('useBacktestEquity asks for the equity of the run', async () => {
    fetchMock.mockImplementation(() =>
      Promise.resolve(
        new Response(JSON.stringify({ dates: [], equity: [], cash: [], open_positions: [] }), {
          status: 200,
          headers: { 'content-type': 'application/json' },
        }),
      ),
    )
    renderHook(() => useBacktestEquity('abcdef123456'), { wrapper: wrapper() })
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(String(fetchMock.mock.calls[0]?.[0])).toBe('/api/backtests/abcdef123456/equity')
  })
})
