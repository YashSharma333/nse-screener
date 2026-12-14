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
    ['/stock/TCS', 'Stock'],
    ['/watchlist', 'Watchlist'],
    ['/nowhere', 'Page not found'],
  ])('%s shows one heading %s', async (path, heading) => {
    at(path)
    expect(await screen.findByRole('heading', { level: 1, name: heading })).toBeInTheDocument()
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
  })
})
