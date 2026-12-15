import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useMemo, useState } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeAll, beforeEach, vi } from 'vitest'
import type { ScanRow } from '@/api/types'
import { ResultsTable } from '@/components/results/ResultsTable'
import { cmp } from '@/model/fixtures'
import { StockDrawer } from './StockDrawer'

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

// jsdom has no layout: give the table a size and a working scrollTop.
beforeAll(() => {
  Object.defineProperty(HTMLElement.prototype, 'clientHeight', { configurable: true, value: 400 })
  Object.defineProperty(HTMLElement.prototype, 'clientWidth', { configurable: true, value: 800 })
  // jsdom ignores scrollTop: store it and fire the scroll event the browser would.
  const tops = new WeakMap<object, number>()
  Object.defineProperty(HTMLElement.prototype, 'scrollTop', {
    configurable: true,
    get(this: HTMLElement) {
      return tops.get(this) ?? 0
    },
    set(this: HTMLElement, value: number) {
      tops.set(this, value)
      this.dispatchEvent(new Event('scroll'))
    },
  })
})
beforeEach(() => {
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string) =>
      Promise.resolve(
        new Response(
          JSON.stringify(
            url === '/api/explain'
              ? { lines: [] }
              : {
                  symbol: 'X',
                  series: 'EQ',
                  bars: [{ date: '2026-02-01', open: 1, high: 2, low: 1, close: 2, volume: 5 }],
                  indicators: { sma_50: [null], sma_200: [null], ema_20: [null] },
                  facts: {
                    avg_volume_20: 1,
                    change_1d: 1,
                    high_52w: 2,
                    low_52w: 1,
                    market_cap_crore: 5,
                    rsi_14: 50,
                  },
                },
          ),
          { status: 200 },
        ),
      ),
    ),
  )
})
afterEach(() => vi.unstubAllGlobals())

const rows: ScanRow[] = Array.from({ length: 3000 }, (_, i) => ({
  symbol: `SYM${String(i)}`,
  series: 'EQ',
  close: 100,
  change_1d: 1,
  market_cap_crore: 10,
  values: {},
}))

function Host({ start }: { start: string | null }) {
  const [open, setOpen] = useState<string | null>(start)
  const symbols = useMemo(() => rows.map((r) => r.symbol), [])
  return (
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <ResultsTable
          rows={rows}
          valueColumns={[]}
          sort={null}
          onSortChange={vi.fn()}
          onOpenStock={setOpen}
          search=""
          activeSymbol={open}
        />
        <StockDrawer
          symbol={open}
          condition={cmp(1)}
          symbols={symbols}
          onSymbolChange={setOpen}
          onClose={() => {
            setOpen(null)
          }}
        />
      </MemoryRouter>
    </QueryClientProvider>
  )
}

describe('drawer with the real results table', () => {
  it('Escape gives focus back to the symbol button of the row', async () => {
    render(<Host start={null} />)
    await userEvent.click(screen.getByRole('button', { name: 'SYM1' }))
    await screen.findByRole('dialog', { name: 'SYM1' })
    await userEvent.keyboard('{Escape}')
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    })
    expect(document.activeElement).toHaveAttribute('data-symbol', 'SYM1')
  }, 20000)

  it('keeps the open symbol mounted when it is far down a 3,000-row table, and returns focus there', async () => {
    render(<Host start="SYM2500" />)
    await screen.findByRole('dialog', { name: 'SYM2500' })
    await waitFor(() => {
      expect(document.querySelector('button[data-symbol="SYM2500"]')).not.toBeNull()
    })
    await userEvent.keyboard('{ArrowDown}')
    await screen.findByRole('dialog', { name: 'SYM2501' })
    await waitFor(() => {
      expect(document.querySelector('button[data-symbol="SYM2501"]')).not.toBeNull()
    })
    await userEvent.keyboard('{Escape}')
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    })
    expect(document.activeElement).toHaveAttribute('data-symbol', 'SYM2501')
  }, 30000)

  it('focus returned to the row after Escape does not open its hover chart', async () => {
    render(<Host start={null} />)
    const button = screen.getByRole('button', { name: 'SYM1' })
    // click without moving the pointer or focus, so nothing but the focus return can start a hover
    fireEvent.click(button)
    await screen.findByRole('dialog', { name: 'SYM1' })
    await userEvent.keyboard('{Escape}')
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    })
    expect(document.activeElement).toHaveAttribute('data-symbol', 'SYM1')
    await new Promise((r) => setTimeout(r, 600))
    expect(screen.queryByRole('tooltip')).not.toBeInTheDocument()
    const asked = (fetch as unknown as { mock: { calls: unknown[][] } }).mock.calls.map((c) =>
      String(c[0]),
    )
    expect(asked.filter((u) => u.includes('days=63'))).toEqual([])
  }, 20000)
})
