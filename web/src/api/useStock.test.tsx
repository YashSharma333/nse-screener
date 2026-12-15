import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { renderHook, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, vi } from 'vitest'
import { cmp } from '@/model/fixtures'
import { HISTORY_DAYS_MAX, isValidSymbol, useExplain, useStock } from './useStock'

function wrapper() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  )
}
const fetchMock = vi.fn()
beforeEach(() => {
  fetchMock.mockReset()
  fetchMock.mockImplementation(() =>
    Promise.resolve(
      new Response(JSON.stringify({ lines: [] }), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      }),
    ),
  )
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => vi.unstubAllGlobals())

describe('isValidSymbol', () => {
  it('follows the API rule: 1 to 20 of A-Z 0-9 & _ -, any case', () => {
    expect(isValidSymbol('M&M')).toBe(true)
    expect(isValidSymbol('bajaj-auto')).toBe(true)
    expect(isValidSymbol('')).toBe(false)
    expect(isValidSymbol('A'.repeat(21))).toBe(false)
    expect(isValidSymbol('../etc')).toBe(false)
    expect(isValidSymbol('A B')).toBe(false)
    expect(isValidSymbol('<img>')).toBe(false)
  })
})

describe('useStock', () => {
  it('asks for the symbol and days', async () => {
    renderHook(() => useStock('AAA', 63), { wrapper: wrapper() })
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1)
    })
    expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/stocks/AAA?days=63')
  })

  it('encodes the symbol and sends nothing for an invalid one', async () => {
    renderHook(() => useStock('M&M', 250), { wrapper: wrapper() })
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1)
    })
    expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/stocks/M%26M?days=250')
    fetchMock.mockClear()
    const { result } = renderHook(() => useStock('../x', 250), { wrapper: wrapper() })
    expect(result.current.fetchStatus).toBe('idle')
    expect(fetchMock).not.toHaveBeenCalled()
  })

  it('keeps the all-history day count in one constant', () => {
    expect(HISTORY_DAYS_MAX).toBe(2600)
  })
})

describe('retry', () => {
  it('does not retry a 422 or a 404', async () => {
    for (const status of [422, 404]) {
      fetchMock.mockReset()
      fetchMock.mockImplementation(() =>
        Promise.resolve(new Response(JSON.stringify({ detail: 'bad' }), { status })),
      )
      const { result, unmount } = renderHook(() => useStock('AAA', 63), { wrapper: wrapper() })
      await waitFor(
        () => {
          expect(result.current.isError).toBe(true)
        },
        { timeout: 3000 },
      )
      expect(fetchMock).toHaveBeenCalledTimes(1)
      unmount()
    }
  }, 15000)
})

describe('retry on a server error', () => {
  it('retries a 500 once, then reports the error', async () => {
    fetchMock.mockReset()
    fetchMock.mockImplementation(() =>
      Promise.resolve(new Response(JSON.stringify({ detail: 'boom' }), { status: 500 })),
    )
    const { result } = renderHook(() => useStock('AAA', 63), { wrapper: wrapper() })
    await waitFor(
      () => {
        expect(result.current.isError).toBe(true)
      },
      { timeout: 5000 },
    )
    expect(fetchMock).toHaveBeenCalledTimes(2)
  }, 15000)
})

describe('useExplain', () => {
  const condition = cmp(1)
  it('posts only when enabled', async () => {
    const { rerender } = renderHook(({ on }: { on: boolean }) => useExplain('AAA', condition, on), {
      wrapper: wrapper(),
      initialProps: { on: false },
    })
    expect(fetchMock).not.toHaveBeenCalled()
    rerender({ on: true })
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1)
    })
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit]
    expect(url).toBe('/api/explain')
    expect(init.method).toBe('POST')
    expect(JSON.parse(init.body as string)).toEqual({ symbol: 'AAA', condition })
  })
})
