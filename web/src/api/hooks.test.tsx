import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, renderHook } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, vi } from 'vitest'
import { useCheckLines } from './hooks'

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
