import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import axe from 'axe-core'
import { useState } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, vi } from 'vitest'
import { fireEvent } from '@testing-library/react'
import { cmp } from '@/model/fixtures'
import { __resetForTests } from '@/store/watchlist'
import { StockDrawer } from './StockDrawer'

const chart = vi.hoisted(() => {
  const series = () => ({ setData: vi.fn(), priceScale: () => ({ applyOptions: vi.fn() }) })
  const state = {
    created: 0,
    removed: 0,
    series: [] as ReturnType<typeof series>[],
    applied: [] as unknown[],
  }
  const createChart = vi.fn(() => {
    state.created += 1
    return {
      addSeries: vi.fn(() => {
        const s = series()
        state.series.push(s)
        return s
      }),
      timeScale: () => ({ fitContent: vi.fn() }),
      applyOptions: vi.fn((o: unknown) => {
        state.applied.push(o)
      }),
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
const explainFails = { on: false }
const gate: { release: (() => void) | null } = { release: null }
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
  chart.state.applied = []
  document.documentElement.classList.remove('dark')
  gate.release = null
  explainFails.on = false
  localStorage.clear()
  __resetForTests()
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string) => {
      urls.push(url)
      if (url === '/api/stocks/AAA?days=126') {
        return new Promise<Response>((resolve) => {
          gate.release = () => {
            resolve(new Response(JSON.stringify(stock('AAA', 412.5, 2.45)), { status: 200 }))
          }
        })
      }
      if (url.startsWith('/api/stocks/BAD'))
        return respond(422, { detail: 'Symbol must be 1 to 20 letters, digits, &, - or _' })
      if (url.startsWith('/api/explain') && explainFails.on) return respond(500, { detail: 'boom' })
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
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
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
    expect(within(why).getByText('EMA > SMA').closest('li')).toHaveTextContent(
      'left 389.5, right 374.5',
    )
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
    expect(screen.getByRole('button', { name: /On watchlist/ })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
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
    const img = screen.getByRole('img', { name: 'Price chart of AAA' })
    expect(img).toBeInTheDocument()
    const result = await axe.run(document.body, {
      rules: { 'color-contrast': { enabled: false }, region: { enabled: false } },
    })
    expect(
      result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join('|')}`),
    ).toEqual([])
  }, 20000)

  it('does not swallow arrow keys that move nothing, so the sheet can scroll', async () => {
    render(<Host />)
    const dialog = await screen.findByRole('dialog', { name: 'AAA' })
    await screen.findByText('₹412.50')
    expect(fireEvent.keyDown(dialog, { key: 'ArrowUp' })).toBe(true) // first symbol: nowhere to go
    expect(fireEvent.keyDown(dialog, { key: 'ArrowDown' })).toBe(false) // moves to BBB
    const field = document.createElement('input')
    dialog.appendChild(field)
    expect(fireEvent.keyDown(field, { key: 'ArrowDown' })).toBe(true) // a text field keeps its arrows
  }, 15000)

  it('feeds the chart the API numbers: 3 candles and an indicator line without its gap', async () => {
    render(<Host />)
    await screen.findByText('₹412.50')
    await waitFor(() => {
      expect(chart.state.series.every((s) => s.setData.mock.calls.length > 0)).toBe(true)
    })
    const [candles, , sma50] = chart.state.series
    expect((candles?.setData.mock.calls[0]?.[0] as unknown[]).length).toBe(3)
    expect(sma50?.setData.mock.calls[0]?.[0]).toEqual([
      { time: '2026-02-02', value: 1.5 },
      { time: '2026-02-03', value: 2.5 },
    ])
  }, 15000)

  it('follows the light and dark theme without rebuilding the chart', async () => {
    render(<Host />)
    await screen.findByText('₹412.50')
    await waitFor(() => {
      expect(chart.state.applied.length).toBeGreaterThan(0)
    })
    const lastText = () =>
      (chart.state.applied[chart.state.applied.length - 1] as { layout: { textColor: string } })
        .layout.textColor
    expect(lastText()).toBe('#374151') // light
    document.documentElement.classList.add('dark')
    await waitFor(() => {
      expect(lastText()).toBe('#d1d5db') // dark
    })
    document.documentElement.classList.remove('dark')
    await waitFor(() => {
      expect(lastText()).toBe('#374151')
    })
    expect(chart.createChart).toHaveBeenCalledTimes(1)
  }, 15000)

  it('shows a storage problem of the watchlist under the star', async () => {
    localStorage.setItem('nse.watchlist.v1', 'not json')
    __resetForTests()
    render(<Host />)
    expect(await screen.findByText(/watchlist could not be read/)).toBeInTheDocument()
  }, 15000)

  it('says a 422 with the server message, and offers Try again for a failed rule check', async () => {
    const { unmount } = render(<Host start="BAD" />)
    expect(await screen.findByText(/Symbol must be 1 to 20 letters/)).toBeInTheDocument()
    unmount()
    explainFails.on = true
    render(<Host />)
    const alert = await screen.findByText(
      'We could not check the rules for this stock.',
      undefined,
      { timeout: 5000 },
    )
    expect(alert.closest('[role="alert"]')).not.toBeNull()
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument()
  }, 15000)

  it('marks the chart busy while another range loads', async () => {
    render(<Host />)
    await screen.findByText('₹412.50')
    await userEvent.click(screen.getByRole('button', { name: '6M' }))
    const img = screen.getByRole('img', { name: 'Price chart of AAA' })
    await waitFor(() => {
      expect(img).toHaveAttribute('aria-busy', 'true')
    })
    gate.release?.()
    await waitFor(() => {
      expect(img).toHaveAttribute('aria-busy', 'false')
    })
  }, 15000)

  it('puts the rupee sign on the 52-week high and low', async () => {
    render(<Host />)
    const facts = await screen.findByRole('region', { name: 'Key facts' })
    expect(facts).toHaveTextContent('₹500')
    expect(facts).toHaveTextContent('₹300')
  }, 15000)

  it('ignores a held arrow key (repeat) but still keeps it from scrolling when it would move', async () => {
    render(<Host />)
    const dialog = await screen.findByRole('dialog', { name: 'AAA' })
    await screen.findByText('₹412.50')
    expect(fireEvent.keyDown(dialog, { key: 'ArrowDown', repeat: true })).toBe(false)
    await new Promise((r) => setTimeout(r, 200))
    expect(screen.getByRole('dialog', { name: 'AAA' })).toBeInTheDocument()
    expect(fireEvent.keyDown(dialog, { key: 'ArrowDown' })).toBe(false)
    expect(await screen.findByRole('dialog', { name: 'BBB' })).toBeInTheDocument()
  }, 15000)

  it('does not fetch a symbol the user stepped past quickly', async () => {
    render(<Host />)
    await screen.findByText('₹412.50')
    await userEvent.keyboard('{ArrowDown}{ArrowDown}')
    await screen.findByRole('dialog', { name: 'ZZZ' })
    expect(await screen.findByText('We have no data for ZZZ.')).toBeInTheDocument()
    expect(urls.some((u) => u.startsWith('/api/stocks/BBB'))).toBe(false)
  }, 15000)
})
