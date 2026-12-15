import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, vi } from 'vitest'
import { __resetForTests } from '@/store/watchlist'
import Stock from './Stock'

vi.mock('lightweight-charts', () => ({
  createChart: () => ({
    addSeries: () => ({ setData: vi.fn(), priceScale: () => ({ applyOptions: vi.fn() }) }),
    timeScale: () => ({ fitContent: vi.fn() }),
    applyOptions: vi.fn(),
    remove: vi.fn(),
  }),
  CandlestickSeries: 'c',
  HistogramSeries: 'h',
  LineSeries: 'l',
}))

const fetchMock = vi.fn()
beforeEach(() => {
  localStorage.clear()
  __resetForTests()
  fetchMock.mockReset()
  fetchMock.mockImplementation((url: string) =>
    Promise.resolve(
      url.includes('/api/stocks/NOPE')
        ? new Response(JSON.stringify({ detail: 'Unknown symbol' }), { status: 404 })
        : new Response(
            JSON.stringify({
              symbol: 'AAA',
              series: 'EQ',
              bars: [{ date: '2026-02-01', open: 1, high: 2, low: 1, close: 2, volume: 5 }],
              indicators: { sma_50: [null], sma_200: [null], ema_20: [null] },
              facts: {
                avg_volume_20: 1,
                change_1d: 1,
                high_52w: 3,
                low_52w: 1,
                market_cap_crore: 5,
                rsi_14: 50,
              },
            }),
            { status: 200 },
          ),
    ),
  )
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => vi.unstubAllGlobals())

function at(path: string) {
  return render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          <Route path="/stock/:symbol" element={<Stock />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('Stock page', () => {
  it('shows the stock without a Why section when there is no scan', async () => {
    at('/stock/aaa')
    expect(await screen.findByRole('heading', { level: 1, name: 'AAA' })).toBeInTheDocument()
    expect(await screen.findByText('₹2.00')).toBeInTheDocument()
    expect(screen.queryByText('Why it matched')).not.toBeInTheDocument()
    expect(fetchMock.mock.calls.map((c) => String(c[0]))).toEqual(['/api/stocks/AAA?days=250'])
  })
  it('says there is no data for an unknown symbol', async () => {
    at('/stock/NOPE')
    expect(await screen.findByText('We have no data for NOPE.')).toBeInTheDocument()
  })
  it('never requests an odd symbol and shows it as plain text', () => {
    at('/stock/' + encodeURIComponent('<img src=x onerror=alert(1)>'))
    expect(
      screen.getByText('We have no data for <img src=x onerror=alert(1)>.'),
    ).toBeInTheDocument()
    expect(document.querySelector('img')).toBeNull()
    expect(fetchMock).not.toHaveBeenCalled()
  })
})
