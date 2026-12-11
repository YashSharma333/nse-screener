import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import { HoverChart } from './HoverChart'

const remove = vi.fn()
const setData = vi.fn()
const createChart = vi.fn(() => ({
  addSeries: () => ({ setData }),
  timeScale: () => ({ fitContent: vi.fn() }),
  remove,
}))
vi.mock('lightweight-charts', () => ({ createChart, LineSeries: {} }))

function wrap(symbol: string) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return render(
    <QueryClientProvider client={client}>
      <HoverChart symbol={symbol} />
    </QueryClientProvider>,
  )
}

function json(body: unknown, status = 200) {
  return Promise.resolve(new Response(JSON.stringify(body), { status }))
}

const stock = {
  symbol: 'TCS',
  series: 'EQ',
  bars: [
    { date: '2026-12-09', open: 1, high: 2, low: 1, close: 10, volume: 5 },
    { date: '2026-12-10', open: 1, high: 2, low: 1, close: null, volume: 5 },
    { date: '2026-12-11', open: 1, high: 2, low: 1, close: 12, volume: 5 },
  ],
}

describe('HoverChart', () => {
  beforeEach(() => vi.clearAllMocks())
  afterEach(() => vi.restoreAllMocks())

  it('shows loading, then draws once with the 63-day request and removes on unmount', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockImplementation(() => json(stock))
    const { unmount } = wrap('TCS')
    expect(screen.getByText('Loading chart…')).toBeInTheDocument()
    await waitFor(() => {
      expect(createChart).toHaveBeenCalledTimes(1)
    })
    expect(screen.getByRole('img', { name: 'Last 63 days close, TCS' })).toBeInTheDocument()
    expect(fetchSpy).toHaveBeenCalledWith('/api/stocks/TCS?days=63', expect.anything())
    expect(setData).toHaveBeenCalledWith([
      { time: '2026-12-09', value: 10 },
      { time: '2026-12-11', value: 12 },
    ])
    unmount()
    expect(remove).toHaveBeenCalledTimes(1)
  })

  it('says there is no chart on a 404, without retrying', async () => {
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockImplementation(() => json({ detail: 'Unknown symbol' }, 404))
    wrap('ZZZ')
    expect(await screen.findByText('No chart for ZZZ.')).toBeInTheDocument()
    expect(createChart).not.toHaveBeenCalled()
    expect(fetchSpy).toHaveBeenCalledTimes(1)
  })

  it('says there is no chart on a network error', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('offline'))
    wrap('TCS')
    expect(await screen.findByText('No chart for TCS.', {}, { timeout: 3000 })).toBeInTheDocument()
  })
})
