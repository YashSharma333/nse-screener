import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { beforeEach, vi } from 'vitest'
import { ApiError } from '@/api/errors'
import type { BacktestRunResponse } from '@/api/types'
import Backtest from './Backtest'

interface State {
  data: unknown
  isPending: boolean
  isError: boolean
  error: unknown
  refetch: () => void
}
const api = vi.hoisted(() => {
  const trade = (symbol: string, entry: string, exit: string, pnl: number, reason: string) => ({
    symbol,
    series: 'EQ',
    entry_date: entry,
    exit_date: exit,
    shares: 10,
    entry_price: 100,
    exit_price: 110,
    exit_reason: reason,
    gross_pnl: pnl + 4,
    costs: 4,
    entry_costs: 2,
    dividends: 0,
    net_pnl: pnl,
    r_multiple: pnl < 0 ? -1 : 2,
    days_held: 7,
  })
  // one object for the whole file: react-query keeps `data` referentially stable
  const trades = {
    data: {
      total: 2,
      limit: 50,
      offset: 0,
      trades: [
        trade('ABB', '2026-01-05', '2026-01-12', 96, 'target'),
        trade('TCS', '2026-01-06', '2026-01-13', -54, 'stop'),
      ],
    },
    isPending: false,
    isError: false,
    isFetching: false,
    error: null,
    refetch: () => undefined,
  }
  return {
    run: null as unknown as State,
    equity: null as unknown as State,
    trades,
  }
})
vi.mock('@/api/hooks', () => ({
  useBacktest: () => api.run,
  useBacktestEquity: () => api.equity,
  useBacktestTrades: () => api.trades,
}))
vi.mock('@/components/backtest/EquityChart', () => ({
  EquityChart: (p: { data: { dates: string[] } }) => (
    <div data-testid="equity-chart">{`${String(p.data.dates.length)} points`}</div>
  ),
}))
vi.mock('@/components/stock/StockDrawer', () => ({
  StockDrawer: (p: { symbol: string | null; symbols: string[]; condition: unknown }) =>
    p.symbol === null ? null : (
      <div data-testid="drawer">{`${p.symbol}|${p.symbols.join(',')}|${p.condition === null ? 'none' : 'condition'}`}</div>
    ),
}))
vi.mock('@/hooks/useMediaQuery', () => ({ useIsPhone: () => false }))

const RUN: BacktestRunResponse = {
  run_id: 'abcdef123456',
  strategy_name: 'Swing Momentum 2R',
  strategy_id: 'swing_momentum_2r',
  params: {
    start: '2018-01-01',
    end: '2026-12-16',
    capital: 500000,
    series: ['EQ', 'SM'],
    include_stcg: true,
  },
  data_date: '2026-12-16',
  survivorship_biased: true,
  signals: 1200,
  started_at: '2026-12-17T10:00:00+00:00',
  summary: {
    trades: 412,
    wins: 236,
    win_rate: 57.28,
    gross_pnl: 150000,
    costs: 20000,
    dividends: 12000,
    net_pnl: 142000,
    price_return_pct: 26,
    total_return_pct: 28.4,
    max_drawdown_pct: 12.3,
    avg_r: 0.4,
    avg_days_held: 7.5,
    final_equity: 642000,
  },
  spec: { name: 'Swing Momentum 2R', exit: { stop_loss_type: 'atr' } },
  cost_rates: {
    default_slippage_bps: 10,
    stt_buy_rate: 0.001,
    exchange_turnover_rate: 0.0000307,
    stcg_statute: 'Section 111A',
  },
  spec_hash: 'f'.repeat(64),
  prices_token: '1:2026-12-16',
  code_version: 'abc1234',
  indicators_schema_version: 3,
  skipped: { no_fill: 3, bad_stop: 0, already_open: 40, slots_full: 7 },
  dividends_unparsed: 114,
  dividends_ignored: 1348,
  seconds: 91.2,
}
const EQUITY = {
  dates: ['2026-01-01', '2026-01-02'],
  equity: [500000, 501000],
  cash: [500000, 400000],
  open_positions: [0, 1],
}
function ok(data: unknown): State {
  return { data, isPending: false, isError: false, error: null, refetch: vi.fn() }
}
function show(path = '/backtests/abcdef123456') {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <Routes>
        <Route path="/backtests/:id" element={<Backtest />} />
        <Route path="/backtests" element={<p>list page</p>} />
      </Routes>
    </MemoryRouter>,
  )
}

beforeEach(() => {
  api.run = ok(RUN)
  api.equity = ok(EQUITY)
})

describe('Backtest page', () => {
  it('has one h1 with the strategy and describes the run', () => {
    show()
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
    expect(screen.getByRole('heading', { level: 1, name: 'Swing Momentum 2R' })).toBeInTheDocument()
    const header = screen.getByTestId('run-facts')
    expect(header).toHaveTextContent('Mon 1 Jan 2018')
    expect(header).toHaveTextContent('Wed 16 Dec 2026')
    expect(header).toHaveTextContent('5,00,000')
    expect(header).toHaveTextContent('EQ, SM')
    expect(header).toHaveTextContent('capital gains tax on')
    expect(header).toHaveTextContent('abc1234')
  })

  it('always shows the survivorship notice', () => {
    show()
    expect(screen.getByRole('note')).toHaveTextContent(/survivorship/i)
  })

  it('shows the summary tiles, price return and total return as two numbers', () => {
    show()
    const summary = screen.getByTestId('summary')
    const tile = (name: string) => within(summary).getByText(name).closest('div') as HTMLElement
    expect(tile('Trades')).toHaveTextContent('412')
    expect(tile('Win rate')).toHaveTextContent('57.28%')
    expect(tile('Net profit')).toHaveTextContent('₹1,42,000')
    expect(tile('Costs')).toHaveTextContent('₹20,000')
    expect(tile('Dividends')).toHaveTextContent('₹12,000')
    expect(tile('Price return')).toHaveTextContent('+26.00%')
    expect(tile('Total return')).toHaveTextContent('+28.40%')
    expect(tile('Max drawdown')).toHaveTextContent('−12.30%')
    expect(tile('Average R')).toHaveTextContent('0.4')
  })

  it('gives the chart the equity points', () => {
    show()
    expect(screen.getByTestId('equity-chart')).toHaveTextContent('2 points')
  })

  it('lists the trades and opens the stock drawer from a symbol', async () => {
    show()
    await userEvent.click(screen.getByRole('button', { name: 'TCS' }))
    expect(screen.getByTestId('drawer')).toHaveTextContent('TCS|ABB,TCS|none')
  })

  it('lists every recorded cost rate, the strategy and the skip counts under How this was run', () => {
    show()
    const panel = screen.getByText('How this was run').closest('details') as HTMLElement
    for (const key of Object.keys(RUN.cost_rates)) {
      expect(panel).toHaveTextContent(key)
    }
    expect(panel).toHaveTextContent('Section 111A')
    expect(panel).toHaveTextContent('"stop_loss_type": "atr"')
    expect(within(panel).getByText('already_open')).toBeInTheDocument()
    expect(panel).toHaveTextContent('114 dividend rows could not be read')
    expect(panel).toHaveTextContent('1,348')
  })

  it('says Backtest not found for an unknown id and links back', () => {
    api.run = {
      data: undefined,
      isPending: false,
      isError: true,
      error: new ApiError(404, 'Unknown backtest run'),
      refetch: vi.fn(),
    }
    show()
    expect(
      screen.getByRole('heading', { level: 1, name: 'Backtest not found' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to Backtests' })).toHaveAttribute(
      'href',
      '/backtests',
    )
  })

  it('shows another error with Retry', async () => {
    const refetch = vi.fn()
    api.run = {
      data: undefined,
      isPending: false,
      isError: true,
      error: new ApiError(0, 'Cannot reach the server.'),
      refetch,
    }
    show()
    expect(screen.getByRole('alert')).toHaveTextContent('Cannot reach the server.')
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(refetch).toHaveBeenCalled()
  })

  it('shows a loading line while the run comes', () => {
    api.run = { data: undefined, isPending: true, isError: false, error: null, refetch: vi.fn() }
    show()
    expect(screen.getByText('Loading backtest…')).toBeInTheDocument()
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
  })

  it('shows an equity error beside the rest of the page', () => {
    api.equity = {
      data: undefined,
      isPending: false,
      isError: true,
      error: new ApiError(404, 'Unknown backtest run'),
      refetch: vi.fn(),
    }
    show()
    expect(screen.getByText('The equity curve could not be loaded.')).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: 'Swing Momentum 2R' })).toBeInTheDocument()
  })
})
