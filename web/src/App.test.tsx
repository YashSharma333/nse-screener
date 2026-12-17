import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'
import App from './App'

vi.mock('@/api/hooks', () => ({
  useHealth: () => ({ data: { ok: true, stale: false, data_date: '2026-12-08' } }),
  useMeta: () => ({ data: { default_series: ['EQ'], series: [], value_columns_max: 8 } }),
  useCatalog: () => ({ data: undefined }),
  useCheckLines: () => ({ data: undefined, isPending: true, isError: false }),
  useScans: () => ({ data: [], isPending: false, isError: false, error: null, refetch: vi.fn() }),
  useBacktests: () => ({
    data: [],
    isPending: false,
    isError: false,
    error: null,
    refetch: vi.fn(),
  }),
}))

function at(path: string) {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <App />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('App routes', () => {
  it.each([
    ['/', 'Scans'],
    ['/scan/new', 'Untitled scan'],
    ['/stock/TCS', 'TCS'],
    ['/watchlist', 'Watchlist'],
    ['/backtests', 'Backtests'],
    ['/nowhere', 'Page not found'],
  ])(
    '%s shows one heading %s',
    async (path, heading) => {
      at(path)
      // a lazy page is transformed on first use, which is slow on a small box: allow it time
      expect(
        await screen.findByRole('heading', { level: 1, name: heading }, { timeout: 15000 }),
      ).toBeInTheDocument()
      expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
    },
    20000,
  ) // the test's own limit must exceed the wait above (the default is 5 s)
})
