import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { vi } from 'vitest'
import { ApiError } from '@/api/errors'
import type { BacktestTrade } from '@/api/types'
import { TradesTable } from './TradesTable'

const api = vi.hoisted(() => ({
  trades: vi.fn(),
  phone: false,
}))
vi.mock('@/api/hooks', () => ({
  useBacktestTrades: (id: string, q: unknown) => api.trades(id, q) as unknown,
}))
vi.mock('@/hooks/useMediaQuery', () => ({ useIsPhone: () => api.phone }))

function trade(i: number, over: Partial<BacktestTrade> = {}): BacktestTrade {
  return {
    symbol: `SYM${String(i)}`,
    series: i % 2 === 0 ? 'EQ' : 'SM',
    entry_date: '2026-01-05',
    exit_date: '2026-01-12',
    shares: 100,
    entry_price: 100,
    exit_price: 110,
    exit_reason: 'target',
    gross_pnl: 1000,
    costs: 40,
    entry_costs: 20,
    dividends: 0,
    net_pnl: 960,
    r_multiple: 2,
    days_held: 7,
    ...over,
  }
}
function answer(total: number, trades: BacktestTrade[]) {
  api.trades.mockReturnValue({
    data: { total, limit: 50, offset: 0, trades },
    isPending: false,
    isError: false,
    isFetching: false,
    error: null,
    refetch: vi.fn(),
  })
}
function table(over: Record<string, unknown> = {}) {
  const props = {
    runId: 'abcdef123456',
    seriesChoices: ['EQ', 'SM'],
    onOpenStock: vi.fn(),
    onSymbols: vi.fn(),
    activeSymbol: null,
    ...over,
  }
  render(<TradesTable {...props} />)
  return props
}
function lastQuery() {
  return api.trades.mock.calls.at(-1)?.[1] as Record<string, unknown>
}

beforeEach(() => {
  api.trades.mockReset()
  api.phone = false
})

describe('TradesTable', () => {
  it('asks for the first 50 trades by entry date and shows a row per trade', () => {
    answer(2, [trade(1), trade(2)])
    table()
    expect(api.trades).toHaveBeenCalledWith('abcdef123456', {
      limit: 50,
      offset: 0,
      sort: 'entry_date',
      descending: false,
      series: null,
    })
    expect(screen.getAllByRole('row')).toHaveLength(3)
    expect(screen.getByText('Showing 1 to 2 of 2 trades')).toBeInTheDocument()
  })

  it('sorts by a column and flips the direction on a second press', async () => {
    answer(2, [trade(1), trade(2)])
    table()
    await userEvent.click(screen.getByRole('button', { name: /^Net profit/ }))
    expect(lastQuery()).toMatchObject({ sort: 'net_pnl', descending: false, offset: 0 })
    await userEvent.click(screen.getByRole('button', { name: /^Net profit/ }))
    expect(lastQuery()).toMatchObject({ sort: 'net_pnl', descending: true })
    expect(screen.getByRole('columnheader', { name: /Net profit/ })).toHaveAttribute(
      'aria-sort',
      'descending',
    )
  })

  it('filters by series and goes back to the first page', async () => {
    answer(120, [trade(1)])
    table()
    await userEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(lastQuery()).toMatchObject({ offset: 50 })
    await userEvent.selectOptions(screen.getByLabelText('Series'), 'SM')
    expect(lastQuery()).toMatchObject({ series: 'SM', offset: 0 })
  })

  it('pages with Previous and Next and shows the range', async () => {
    answer(120, [trade(1)])
    table()
    expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(lastQuery()).toMatchObject({ offset: 50 })
    await userEvent.click(screen.getByRole('button', { name: 'Next' }))
    expect(lastQuery()).toMatchObject({ offset: 100 })
    expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()
    await userEvent.click(screen.getByRole('button', { name: 'Previous' }))
    expect(lastQuery()).toMatchObject({ offset: 50 })
  })

  it('opens a stock when its symbol is pressed and hands the symbols to the page', async () => {
    answer(2, [trade(1), trade(2)])
    const props = table()
    await userEvent.click(screen.getByRole('button', { name: 'SYM2' }))
    expect(props.onOpenStock).toHaveBeenCalledWith('SYM2')
    expect(props.onSymbols).toHaveBeenCalledWith(['SYM1', 'SYM2'])
  })

  it('shows the money and the reason with a sign on a loss', () => {
    answer(1, [trade(1, { net_pnl: -1250, exit_reason: 'gap_stop' })])
    table()
    const row = screen.getAllByRole('row')[1] as HTMLElement
    expect(within(row).getByText('−1,250')).toBeInTheDocument()
    expect(within(row).getByText('gap stop')).toBeInTheDocument()
  })

  it('becomes cards on a phone', () => {
    api.phone = true
    answer(2, [trade(1), trade(2)])
    table()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
    expect(screen.getAllByRole('article')).toHaveLength(2)
    expect(within(screen.getAllByRole('article')[0] as HTMLElement).getByText('SYM1')).toBeVisible()
  })

  it('says so when there are no trades', () => {
    answer(0, [])
    table()
    expect(screen.getByText('No trades.')).toBeInTheDocument()
  })

  it('shows the error with Retry', async () => {
    const refetch = vi.fn()
    api.trades.mockReturnValue({
      data: undefined,
      isPending: false,
      isError: true,
      isFetching: false,
      error: new ApiError(404, 'Unknown backtest run'),
      refetch,
    })
    table()
    expect(screen.getByRole('alert')).toHaveTextContent('Unknown backtest run')
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(refetch).toHaveBeenCalled()
  })

  it('shows a loading line while the first page comes', () => {
    api.trades.mockReturnValue({
      data: undefined,
      isPending: true,
      isError: false,
      isFetching: true,
      error: null,
      refetch: vi.fn(),
    })
    table()
    expect(screen.getByText('Loading trades…')).toBeInTheDocument()
  })
})
