import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, vi } from 'vitest'
import { ApiError } from '@/api/errors'
import type { BacktestListItem } from '@/api/types'
import Backtests from './Backtests'

interface State {
  data: unknown
  isPending: boolean
  isError: boolean
  error: unknown
  refetch: () => void
}
const api = vi.hoisted((): { runs: State; jobs: State } => ({
  runs: { data: [], isPending: false, isError: false, error: null, refetch: () => undefined },
  jobs: { data: [], isPending: false, isError: false, error: null, refetch: () => undefined },
}))
vi.mock('@/api/hooks', () => ({
  useAuthMe: () => ({ data: null, isPending: false, isError: false }),
  useCatalog: () => ({ data: undefined, isPending: false, isError: false }),
  useScans: () => ({ data: [], isPending: false, isError: false, error: null, refetch: () => undefined }),
  useMyScans: () => ({ data: [], isPending: false, isError: false, error: null, refetch: () => undefined }),
  useBacktests: () => api.runs,
  useBacktestJobs: () => api.jobs,
}))

function run(id: string, over: Partial<BacktestListItem> = {}): BacktestListItem {
  return {
    run_id: id,
    strategy_name: `Strategy ${id}`,
    strategy_id: `strategy_${id}`,
    params: {
      start: '2018-01-01',
      end: '2026-12-16',
      capital: 500000,
      series: null,
      include_stcg: false,
    },
    data_date: '2026-12-16',
    survivorship_biased: true,
    signals: 1200,
    started_at: '2026-12-17T10:00:00+00:00',
    summary: {
      trades: 412,
      wins: 236,
      win_rate: 57.28,
      gross_pnl: 100,
      costs: 20,
      dividends: 5,
      net_pnl: 85,
      price_return_pct: 41.2,
      total_return_pct: 44.5,
      max_drawdown_pct: 12.3,
      avg_r: 0.4,
      avg_days_held: 7.5,
      final_equity: 722500,
    },
    ...over,
  }
}
function ok(data: BacktestListItem[]) {
  api.runs = { data, isPending: false, isError: false, error: null, refetch: () => undefined }
}
function show() {
  return render(
    <MemoryRouter>
      <Backtests />
    </MemoryRouter>,
  )
}

beforeEach(() => {
  api.runs = { data: [], isPending: false, isError: false, error: null, refetch: () => undefined }
})

describe('Backtests', () => {
  it('has one h1', () => {
    ok([run('aaaaaaaaaaaa')])
    show()
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
    expect(screen.getByRole('heading', { level: 1, name: 'Backtests' })).toBeInTheDocument()
  })

  it('lists the runs in the order the API gave (newest first) with their numbers', () => {
    ok([
      run('bbbbbbbbbbbb', { strategy_name: 'Newer' }),
      run('aaaaaaaaaaaa', { strategy_name: 'Older' }),
    ])
    show()
    const cards = screen.getAllByRole('article')
    expect(cards.map((c) => within(c).getByRole('heading').textContent)).toEqual(['Newer', 'Older'])
    const first = cards[0]
    expect(first).toHaveTextContent('Mon 1 Jan 2018')
    expect(first).toHaveTextContent('Wed 16 Dec 2026')
    expect(first).toHaveTextContent('412 trades')
    expect(first).toHaveTextContent('57.28% won')
    expect(first).toHaveTextContent('+44.50%')
    expect(first).toHaveTextContent('−12.30%')
  })

  it('shows a negative total return with its sign', () => {
    ok([run('aaaaaaaaaaaa', { summary: { ...run('x').summary, total_return_pct: -8.2 } })])
    show()
    expect(screen.getByRole('article')).toHaveTextContent('−8.20%')
  })

  it('says on every card that the result is survivorship-biased', () => {
    ok([run('aaaaaaaaaaaa'), run('bbbbbbbbbbbb')])
    show()
    for (const card of screen.getAllByRole('article')) {
      expect(card).toHaveTextContent(/survivorship/i)
    }
  })

  it('links each card to its run', () => {
    ok([run('aaaaaaaaaaaa')])
    show()
    expect(screen.getByRole('link', { name: /open strategy aaaaaaaaaaaa/i })).toHaveAttribute(
      'href',
      '/backtests/aaaaaaaaaaaa',
    )
  })

  it('shows the empty state without a CLI command', () => {
    show()
    expect(screen.getByText(/no saved backtests/i)).toBeInTheDocument()
    expect(screen.queryByText(/src\.backtest\.cli/i)).not.toBeInTheDocument()
  })

  it('shows a skeleton while loading', () => {
    api.runs = { ...api.runs, data: undefined, isPending: true }
    show()
    expect(screen.getByLabelText('Loading backtests')).toHaveAttribute('aria-busy', 'true')
    expect(screen.queryByText(/no saved backtests/i)).not.toBeInTheDocument()
  })

  it('shows the error detail and Retry refetches', async () => {
    const refetch = vi.fn()
    api.runs = {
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
    expect(screen.queryByText(/no saved backtests/i)).not.toBeInTheDocument()
  })

  it('lets a long strategy name wrap instead of scrolling sideways', () => {
    ok([run('aaaaaaaaaaaa', { strategy_name: 'A'.repeat(200) })])
    show()
    const card = screen.getByRole('article')
    expect(card.className).toContain('min-w-0')
    expect(within(card).getByRole('heading').className).toContain('break-words')
    expect(card.innerHTML).not.toContain('overflow-x')
  })

  it('opens the 4-card visual strategy builder with togglable max holding days', async () => {
    show()
    await userEvent.click(screen.getByRole('button', { name: 'New Backtest' }))
    expect(screen.getByRole('heading', { name: '1. Entry Rules' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: '2. Initial Stop-Loss' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: '3. Exit & Trade Management' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: '4. Position Sizing & Costs' })).toBeInTheDocument()
    expect(screen.queryByRole('spinbutton', { name: 'Max holding days' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('checkbox', { name: 'Limit max holding days' }))
    expect(screen.getByRole('spinbutton', { name: 'Max holding days' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Run Backtest' })).toBeInTheDocument()
    await userEvent.selectOptions(screen.getByLabelText('Trailing stop'), 'custom_rule')
    expect(screen.getByLabelText('Trailing stop')).toHaveValue('custom_rule')
  })

  it('shows side-by-side comparison table when 2 runs are selected', async () => {
    ok([
      run('aaaaaaaaaaaa', { strategy_name: 'Alpha' }),
      run('bbbbbbbbbbbb', { strategy_name: 'Beta' }),
    ])
    show()
    const checkboxes = screen.getAllByRole('checkbox', { name: 'Compare' })
    await userEvent.click(checkboxes[0] as HTMLElement)
    await userEvent.click(checkboxes[1] as HTMLElement)
    const table = screen.getByRole('region', { name: 'Compare runs' })
    expect(table).toHaveTextContent('Alpha')
    expect(table).toHaveTextContent('Beta')
  })
})
