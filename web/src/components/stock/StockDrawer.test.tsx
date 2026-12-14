import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import axe from 'axe-core'
import { useState } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, vi } from 'vitest'
import { cmp } from '@/model/fixtures'
import { __resetForTests } from '@/store/watchlist'
import { StockDrawer } from './StockDrawer'

const chart = vi.hoisted(() => {
  const series = () => ({ setData: vi.fn(), priceScale: () => ({ applyOptions: vi.fn() }) })
  const state = { created: 0, removed: 0, series: [] as ReturnType<typeof series>[] }
  const createChart = vi.fn(() => {
    state.created += 1
    return {
      addSeries: vi.fn(() => {
        const s = series()
        state.series.push(s)
        return s
      }),
      timeScale: () => ({ fitContent: vi.fn() }),
      remove: vi.fn(() => {
        state.removed += 1
      }),
    }
  })
  return { state, createChart }
})
vi.mock('lightweight-charts', () => ({
  createChart: chart.createChart,
  CandlestickSeries: 'candles',
  HistogramSeries: 'hist',
  LineSeries: 'line',
}))

function stock(symbol: string, close: number, change: number) {
  const bars = [0, 1, 2].map((i) => ({
    date: `2026-02-0${String(i + 1)}`,
    open: close - 1,
    high: close + 1,
    low: close - 2,
    close: i === 2 ? close : close - 1,
    volume: 1000 + i,
  }))
  const line = [null, 1.5, 2.5]
  return {
    symbol,
    series: 'EQ',
    bars,
    indicators: { sma_50: line, sma_200: line, ema_20: line },
    facts: {
      avg_volume_20: 1289.5,
      change_1d: change,
      high_52w: 500,
      low_52w: 300,
      market_cap_crore: 250000,
      rsi_14: 61.5,
    },
  }
}
const explain = {
  lines: [
    { path: '', on: true, passed: true, left: null, right: null, text: 'all of 3 parts' },
    { path: '0', on: true, passed: true, left: 389.5, right: 374.5, text: 'EMA > SMA' },
    { path: '1', on: true, passed: false, left: 1, right: 2, text: 'volume check' },
    { path: '2', on: false, passed: null, left: null, right: null, text: 'switched off rule' },
  ],
}

const urls: string[] = []
function respond(status = 200, body: unknown = null) {
  return Promise.resolve(
    new Response(JSON.stringify(body ?? {}), {
      status,
      headers: { 'content-type': 'application/json' },
    }),
  )
}
beforeEach(() => {
  urls.length = 0
  chart.createChart.mockClear()
  chart.state.created = 0
  chart.state.removed = 0
  chart.state.series = []
  localStorage.clear()
  __resetForTests()
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string) => {
      urls.push(url)
      if (url.startsWith('/api/stocks/AAA')) return respond(200, stock('AAA', 412.5, 2.45))
      if (url.startsWith('/api/stocks/BBB')) return respond(200, stock('BBB', 100, -1.2))
      if (url.startsWith('/api/stocks/')) return respond(404, { detail: 'Unknown symbol' })
      return respond(200, explain)
    }),
  )
})
afterEach(() => vi.unstubAllGlobals())

function Host({ start = 'AAA' as string | null }) {
  const [symbol, setSymbol] = useState<string | null>(start)
  return (
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter>
        <button
          data-symbol="AAA"
          onClick={() => {
            setSymbol('AAA')
          }}
        >
          row AAA
        </button>
        <StockDrawer
          symbol={symbol}
          condition={cmp(1)}
          symbols={['AAA', 'BBB', 'ZZZ']}
          onSymbolChange={setSymbol}
          onClose={() => {
            setSymbol(null)
          }}
        />
      </MemoryRouter>
    </QueryClientProvider>
  )
}

describe('StockDrawer', () => {
  it('shows symbol, series, close and signed change; draws the chart once', async () => {
    render(<Host />)
    const dialog = await screen.findByRole('dialog', { name: 'AAA' })
    expect(await within(dialog).findByText('₹412.50')).toBeInTheDocument()
    expect(within(dialog).getByText('+2.45%')).toBeInTheDocument()
    expect(within(dialog).getByText('Series EQ')).toBeInTheDocument()
    await waitFor(() => {
      expect(chart.createChart).toHaveBeenCalledTimes(1)
    })
    // candles, volume, three lines: every series got data from the API
    await waitFor(() => {
      expect(chart.state.series.every((s) => s.setData.mock.calls.length > 0)).toBe(true)
    })
    expect(chart.state.series).toHaveLength(5)
  }, 15000)

  it('range buttons request days=63 and days=250 and All the API maximum', async () => {
    render(<Host />)
    await screen.findByText('₹412.50')
    expect(urls).toContain('/api/stocks/AAA?days=250')
    await userEvent.click(screen.getByRole('button', { name: '3M' }))
    await waitFor(() => {
      expect(urls).toContain('/api/stocks/AAA?days=63')
    })
    expect(screen.getByRole('button', { name: '3M' })).toHaveAttribute('aria-pressed', 'true')
    await userEvent.click(screen.getByRole('button', { name: 'All' }))
    await waitFor(() => {
      expect(urls).toContain('/api/stocks/AAA?days=2600')
    })
    await userEvent.click(screen.getByRole('button', { name: '1Y' }))
    expect(screen.getByRole('button', { name: '1Y' })).toHaveAttribute('aria-pressed', 'true')
    expect(chart.createChart).toHaveBeenCalledTimes(1)
  }, 15000)

  it('lists the rules with marks and greys a switched-off rule', async () => {
    render(<Host />)
    const why = await screen.findByRole('region', { name: 'Why it matched' })
    expect(within(why).getByText('EMA > SMA').closest('li')).toHaveTextContent('✓')
    expect(within(why).getByText('volume check').closest('li')).toHaveTextContent('✗')
    const off = within(why).getByText('switched off rule').closest('li')
    expect(off).toHaveClass('text-muted-foreground')
    expect(off).toHaveTextContent('off')
    expect(within(why).getByText('EMA > SMA').closest('li')).toHaveTextContent('left 389.5, right 374.5')
  }, 15000)

  it('shows the key facts', async () => {
    render(<Host />)
    const facts = await screen.findByRole('region', { name: 'Key facts' })
    expect(facts).toHaveTextContent('52-week high')
    expect(facts).toHaveTextContent('₹2,50,000 cr')
    expect(facts).toHaveTextContent('61.5')
  }, 15000)

  it('ArrowDown moves to the next symbol and fetches it', async () => {
    render(<Host />)
    await screen.findByText('₹412.50')
    await userEvent.keyboard('{ArrowDown}')
    expect(await screen.findByRole('dialog', { name: 'BBB' })).toBeInTheDocument()
    expect(await screen.findByText('₹100.00')).toBeInTheDocument()
    expect(urls).toContain('/api/stocks/BBB?days=250')
    expect(screen.getByText('−1.20%')).toBeInTheDocument()
    await userEvent.keyboard('{ArrowUp}')
    expect(await screen.findByRole('dialog', { name: 'AAA' })).toBeInTheDocument()
  }, 15000)

  it('a 404 says there is no data for the symbol', async () => {
    render(<Host start="ZZZ" />)
    expect(await screen.findByText('We have no data for ZZZ.')).toBeInTheDocument()
  }, 15000)

  it('the star toggles the watchlist', async () => {
    render(<Host />)
    const star = await screen.findByRole('button', { name: /Add to watchlist/ })
    await userEvent.click(star)
    expect(screen.getByRole('button', { name: /On watchlist/ })).toHaveAttribute('aria-pressed', 'true')
    expect(JSON.parse(localStorage.getItem('nse.watchlist.v1') ?? '{}')).toMatchObject({
      symbols: ['AAA'],
    })
    await userEvent.click(screen.getByRole('button', { name: /On watchlist/ }))
    expect(screen.getByRole('button', { name: /Add to watchlist/ })).toBeInTheDocument()
  }, 15000)

  it('links to the full page', async () => {
    render(<Host />)
    expect(await screen.findByRole('link', { name: 'Open full page' })).toHaveAttribute(
      'href',
      '/stock/AAA',
    )
  }, 15000)

  it('Escape closes, removes the chart and returns focus to the row', async () => {
    render(<Host start={null} />)
    await userEvent.click(screen.getByRole('button', { name: 'row AAA' }))
    await screen.findByText('₹412.50')
    await waitFor(() => {
      expect(chart.createChart).toHaveBeenCalled()
    })
    await userEvent.keyboard('{Escape}')
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    })
    expect(chart.state.removed).toBe(chart.createChart.mock.calls.length)
    expect(chart.state.removed).toBeGreaterThan(0)
    expect(document.activeElement).toHaveAttribute('data-symbol', 'AAA')
  }, 15000)

  it('has a text alternative for the chart and no axe violations', async () => {
    render(<Host />)
    await screen.findByText('₹412.50')
    const img = screen.getByRole('img', { name: /AAA, 3 days from 2026-02-01 to 2026-02-03/ })
    expect(img).toBeInTheDocument()
    const result = await axe.run(document.body, {
      rules: { 'color-contrast': { enabled: false }, region: { enabled: false } },
    })
    expect(result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join('|')}`)).toEqual(
      [],
    )
  }, 20000)
})
