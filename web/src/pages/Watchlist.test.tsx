import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { afterEach, beforeEach, vi } from 'vitest'
import { __resetForTests } from '@/store/watchlist'
import Watchlist from './Watchlist'

vi.mock('@/components/stock/StockDrawer', () => ({
  StockDrawer: (p: { symbol: string | null; symbols: string[] }) =>
    p.symbol === null ? null : (
      <div data-testid="drawer">{`${p.symbol}|${p.symbols.join(',')}`}</div>
    ),
}))
vi.mock('@/components/results/HoverChart', () => ({
  HoverChart: ({ symbol }: { symbol: string }) => (
    <div data-testid="hover">{`chart ${symbol}`}</div>
  ),
}))

const urls: string[] = []
function stock(close: number, change: number) {
  return {
    symbol: 'X',
    series: 'EQ',
    bars: [{ date: '2026-02-01', open: 1, high: 2, low: 1, close, volume: 5 }],
    indicators: { sma_50: [null], sma_200: [null], ema_20: [null] },
    facts: {
      avg_volume_20: 1,
      change_1d: change,
      high_52w: 2,
      low_52w: 1,
      market_cap_crore: 5,
      rsi_14: 50,
    },
  }
}
beforeEach(() => {
  urls.length = 0
  localStorage.clear()
  __resetForTests()
  vi.stubGlobal(
    'fetch',
    vi.fn((url: string) => {
      urls.push(url)
      if (url.includes('/api/stocks/BOOM'))
        return Promise.resolve(new Response(JSON.stringify({ detail: 'boom' }), { status: 500 }))
      if (url.includes('/api/stocks/GONE'))
        return Promise.resolve(
          new Response(JSON.stringify({ detail: 'Unknown symbol' }), { status: 404 }),
        )
      return Promise.resolve(new Response(JSON.stringify(stock(412.5, 2.45)), { status: 200 }))
    }),
  )
})
afterEach(() => vi.unstubAllGlobals())

function seed(symbols: string[]) {
  localStorage.setItem('nse.watchlist.v1', JSON.stringify({ version: 1, symbols }))
}
function stored(): unknown {
  const raw = JSON.parse(localStorage.getItem('nse.watchlist.v1') ?? '{}') as { symbols?: unknown }
  return raw.symbols
}
function page() {
  return render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <MemoryRouter>
        <Watchlist />
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

describe('Watchlist page', () => {
  it('shows the empty state and no Clear all', () => {
    page()
    expect(screen.getByRole('heading', { level: 1, name: 'Watchlist' })).toBeInTheDocument()
    expect(screen.getByText('Star a stock in its drawer to keep it here.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Clear all' })).not.toBeInTheDocument()
  })

  it('shows close and change per row; a 404 row says "no data" and does not block the others', async () => {
    seed(['AAA', 'GONE'])
    page()
    const aaa = (await screen.findByText('₹412.50')).closest('li')
    expect(aaa).toHaveTextContent('AAA')
    expect(aaa).toHaveTextContent('+2.45%')
    const gone = (await screen.findByText('no data')).closest('li')
    expect(gone).toHaveTextContent('GONE')
    expect(
      within(gone as HTMLElement).getByRole('button', { name: 'Remove GONE' }),
    ).toBeInTheDocument()
    expect(urls.sort()).toEqual(['/api/stocks/AAA?days=63', '/api/stocks/GONE?days=63'])
  })

  it('clicking a symbol opens the drawer on the watchlist order', async () => {
    seed(['AAA', 'BBB'])
    page()
    await userEvent.click(await screen.findByRole('button', { name: 'BBB' }))
    expect(screen.getByTestId('drawer')).toHaveTextContent('BBB|AAA,BBB')
  })

  it('shows the hover chart for a symbol after the delay', async () => {
    seed(['AAA'])
    page()
    await userEvent.hover(await screen.findByRole('button', { name: 'AAA' }))
    expect(await screen.findByTestId('hover', undefined, { timeout: 2000 })).toHaveTextContent(
      'chart AAA',
    )
  })

  it('removing a row updates storage', async () => {
    seed(['AAA', 'BBB'])
    page()
    await userEvent.click(await screen.findByRole('button', { name: 'Remove AAA' }))
    expect(screen.queryByRole('button', { name: 'AAA' })).not.toBeInTheDocument()
    expect(stored()).toEqual(['BBB'])
  })

  it('Clear all asks first, Cancel keeps the list, confirming empties it', async () => {
    seed(['AAA', 'BBB'])
    page()
    await userEvent.click(await screen.findByRole('button', { name: 'Clear all' }))
    expect(screen.getByText('Remove all 2 symbols from the watchlist?')).toBeInTheDocument()
    expect(stored()).toEqual(['AAA', 'BBB'])
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.getByRole('button', { name: 'AAA' })).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Clear all' }))
    await userEvent.click(screen.getByRole('button', { name: 'Yes, clear all' }))
    expect(screen.getByText('Star a stock in its drawer to keep it here.')).toBeInTheDocument()
    expect(stored()).toEqual([])
  })

  it('does not load a row that is not in view yet', async () => {
    vi.stubGlobal(
      'IntersectionObserver',
      class {
        observe = vi.fn()
        disconnect = vi.fn()
      },
    )
    seed(['AAA'])
    page()
    expect(await screen.findByRole('button', { name: 'AAA' })).toBeInTheDocument()
    expect(urls).toEqual([])
  })

  it('moves focus into the Clear all confirm, Escape cancels and focus returns to Clear all', async () => {
    seed(['AAA', 'BBB'])
    page()
    await userEvent.click(await screen.findByRole('button', { name: 'Clear all' }))
    expect(screen.getByRole('button', { name: 'Cancel' })).toHaveFocus()
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Clear all' })).toHaveFocus()
    expect(stored()).toEqual(['AAA', 'BBB'])
  })

  it('after Yes the list is empty and focus goes to the heading', async () => {
    seed(['AAA'])
    page()
    await userEvent.click(await screen.findByRole('button', { name: 'Clear all' }))
    await userEvent.click(screen.getByRole('button', { name: 'Yes, clear all' }))
    expect(screen.getByRole('heading', { level: 1, name: 'Watchlist' })).toHaveFocus()
  })

  it('keeps the confirm count current when the list changes while it is open, and closes it when empty', async () => {
    seed(['AAA', 'BBB'])
    page()
    await userEvent.click(await screen.findByRole('button', { name: 'Clear all' }))
    await userEvent.click(screen.getByRole('button', { name: 'Remove AAA' }))
    expect(screen.getByText('Remove all 1 symbol from the watchlist?')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Remove BBB' }))
    expect(screen.queryByRole('alertdialog')).not.toBeInTheDocument()
    expect(screen.getByText('Star a stock in its drawer to keep it here.')).toBeInTheDocument()
  })

  it('shows "invalid symbol" with Remove and sends no request for it', async () => {
    seed(['A B'])
    page()
    const row = (await screen.findByText('invalid symbol')).closest('li') as HTMLElement
    await userEvent.click(within(row).getByRole('button', { name: 'Remove A B' }))
    expect(urls).toEqual([])
    expect(stored()).toEqual([])
  })

  it('a server error shows "could not load" with a Retry that asks again', async () => {
    seed(['BOOM'])
    page()
    expect(
      await screen.findByText('could not load', undefined, { timeout: 5000 }),
    ).toBeInTheDocument()
    const before = urls.length
    await userEvent.click(screen.getByRole('button', { name: 'Retry BOOM' }))
    await vi.waitFor(() => {
      expect(urls.length).toBeGreaterThan(before)
    })
  }, 20000)

  it('removing a row moves focus to the next row, or to the heading when none is left', async () => {
    seed(['AAA', 'BBB'])
    page()
    await userEvent.click(await screen.findByRole('button', { name: 'Remove AAA' }))
    expect(screen.getByRole('button', { name: 'BBB' })).toHaveFocus()
    await userEvent.click(screen.getByRole('button', { name: 'Remove BBB' }))
    expect(screen.getByRole('heading', { level: 1, name: 'Watchlist' })).toHaveFocus()
  })

  it('finds the next row to focus even when a stored symbol contains a quote', async () => {
    seed(['A"B', 'BBB'])
    page()
    await userEvent.click(await screen.findByRole('button', { name: 'Remove BBB' }))
    expect(screen.getByRole('button', { name: 'A"B' })).toHaveFocus()
  })

  it('Escape closes a hover chart that the mouse opened', async () => {
    seed(['AAA'])
    page()
    await userEvent.hover(await screen.findByRole('button', { name: 'AAA' }))
    expect(await screen.findByTestId('hover', undefined, { timeout: 2000 })).toBeInTheDocument()
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByTestId('hover')).not.toBeInTheDocument()
  })

  it('the confirm is described by its question', async () => {
    seed(['AAA', 'BBB'])
    page()
    await userEvent.click(await screen.findByRole('button', { name: 'Clear all' }))
    expect(screen.getByRole('alertdialog')).toHaveAccessibleDescription(
      'Remove all 2 symbols from the watchlist?',
    )
  })
})
