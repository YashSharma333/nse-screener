import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, vi } from 'vitest'
import { __resetForTests } from '@/store/watchlist'
import Watchlist from './Watchlist'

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

function renderPage() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <Watchlist />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  localStorage.clear()
  __resetForTests()
  localStorage.setItem(
    'nse.watchlist.v1',
    JSON.stringify({ version: 1, symbols: ['AAA', 'BBB', 'CCC'] }),
  )
  vi.stubGlobal(
    'fetch',
    vi.fn(() =>
      Promise.resolve(
        new Response(
          JSON.stringify({
            symbol: 'X',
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
    ),
  )
})
afterEach(() => vi.unstubAllGlobals())

describe('Watchlist with the real drawer', () => {
  it('Escape returns focus to the row the drawer ended on, without opening its hover chart', async () => {
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter>
          <Watchlist />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    await userEvent.click(await screen.findByRole('button', { name: 'AAA' }))
    await screen.findByRole('dialog', { name: 'AAA' })
    await userEvent.keyboard('{ArrowDown}')
    await screen.findByRole('dialog', { name: 'BBB' })
    await userEvent.keyboard('{Escape}')
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    })
    const bbb = screen.getByRole('button', { name: 'BBB' })
    expect(bbb).toHaveFocus()
    expect(bbb).toHaveAttribute('data-symbol', 'BBB')
    // the hover chart opens 300 ms after a focus; returned focus must not start it
    await new Promise((r) => setTimeout(r, 600))
    expect(screen.queryByRole('img', { name: /Last 63 days close/ })).not.toBeInTheDocument()
    expect(screen.queryByText('Loading chart…')).not.toBeInTheDocument()
  }, 20000)

  it('unstarring the open symbol does not strand the drawer; Escape lands on a neighbour row', async () => {
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'BBB' }))
    await screen.findByRole('dialog', { name: 'BBB' })
    await userEvent.click(await screen.findByRole('button', { name: /On watchlist/ }))
    await userEvent.keyboard('{ArrowDown}')
    await screen.findByRole('dialog', { name: 'CCC' })
    await userEvent.keyboard('{ArrowUp}')
    await screen.findByRole('dialog', { name: 'BBB' })
    await userEvent.keyboard('{Escape}')
    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    })
    expect(screen.queryByRole('button', { name: 'BBB' })).not.toBeInTheDocument()
    expect(document.activeElement).toHaveAttribute('data-symbol', 'CCC')
  }, 20000)

  it('describes the arrow keys as stepping through the list, not the results', async () => {
    renderPage()
    await userEvent.click(await screen.findByRole('button', { name: 'AAA' }))
    const dialog = await screen.findByRole('dialog', { name: 'AAA' })
    expect(dialog).toHaveAccessibleDescription(/step through the list/)
  }, 20000)
})
