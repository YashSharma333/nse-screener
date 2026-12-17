import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { HistoryResponse } from '@/api/types'
import { ApiError } from '@/api/errors'
import { cmp } from '@/model/fixtures'
import { HistoryPanel, type HistoryPanelProps } from './HistoryPanel'

const mocks = vi.hoisted(() => {
  const state: Record<string, unknown> = { phase: 'idle', elapsedSeconds: 0, attempt: 0 }
  return { run: vi.fn(), cancel: vi.fn(), state }
})
vi.mock('@/api/useHistory', () => ({
  useHistory: () => ({ run: mocks.run, cancel: mocks.cancel, state: mocks.state }),
}))

const RESULT: HistoryResponse = {
  data_date: '2026-12-16',
  days: ['2026-12-15', '2026-12-16'],
  counts: [1, 1],
  rows: [{ symbol: 'AAA', series: 'EQ', days_hit: [0, 1] }],
  total_stocks: 1,
  truncated: false,
  stocks_scanned: 3419,
  seconds: 4.2,
}

function props(over: Partial<HistoryPanelProps> = {}): HistoryPanelProps {
  return {
    condition: cmp(1),
    series: ['EQ'],
    minCapSet: false,
    onOpenStock: vi.fn(),
    onSymbols: vi.fn(),
    activeSymbol: null,
    ...over,
  }
}

beforeEach(() => {
  mocks.run.mockReset()
  mocks.cancel.mockReset()
  mocks.state = { phase: 'idle', elapsedSeconds: 0, attempt: 0 }
})

describe('HistoryPanel', () => {
  it('does nothing until Show history is pressed, then posts rules, 20 days and the series', async () => {
    render(<HistoryPanel {...props({ series: ['EQ', 'BE'] })} />)
    expect(mocks.run).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Show history' }))
    expect(mocks.run).toHaveBeenCalledWith(cmp(1), 20, ['EQ', 'BE'])
  })

  it('offers 10, 20 and 60 days and posts the chosen one', async () => {
    render(<HistoryPanel {...props()} />)
    const choices = screen.getAllByRole('button', { name: /^\d+ days$/ })
    expect(choices.map((b) => b.textContent)).toEqual(['10 days', '20 days', '60 days'])
    expect(screen.getByRole('button', { name: '20 days' })).toHaveAttribute('aria-pressed', 'true')
    await userEvent.click(screen.getByRole('button', { name: '60 days' }))
    expect(screen.getByRole('button', { name: '60 days' })).toHaveAttribute('aria-pressed', 'true')
    await userEvent.click(screen.getByRole('button', { name: 'Show history' }))
    expect(mocks.run).toHaveBeenCalledWith(cmp(1), 60, ['EQ'])
  })

  it('is disabled with its reason when the rules cannot run', () => {
    render(<HistoryPanel {...props({ disabledReason: 'Every rule is switched off' })} />)
    expect(screen.getByRole('button', { name: 'Show history' })).toBeDisabled()
    expect(screen.getByText('Every rule is switched off')).toBeInTheDocument()
  })

  it('says the minimum market cap box is not applied, only when one is set', () => {
    const { rerender } = render(<HistoryPanel {...props()} />)
    expect(screen.queryByText(/minimum market cap/i)).not.toBeInTheDocument()
    rerender(<HistoryPanel {...props({ minCapSet: true })} />)
    expect(screen.getByText(/minimum market cap box is not applied/i)).toBeInTheDocument()
  })

  it('shows progress and a Cancel while it runs', async () => {
    mocks.state = { phase: 'running', elapsedSeconds: 7, attempt: 1 }
    render(<HistoryPanel {...props()} />)
    expect(screen.getByRole('button', { name: 'Show history' })).toBeDisabled()
    expect(screen.getByText(/7 s/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(mocks.cancel).toHaveBeenCalled()
  })

  it('shows the waiting message while the server is busy', () => {
    mocks.state = { phase: 'waiting', elapsedSeconds: 2, attempt: 2 }
    render(<HistoryPanel {...props()} />)
    expect(
      screen.getByText(/Another scan is running, trying again… \(attempt 2 of 6\)/),
    ).toBeInTheDocument()
  })

  it('shows the API message and a Retry that runs again', async () => {
    mocks.state = {
      phase: 'error',
      elapsedSeconds: 0,
      attempt: 1,
      error: new ApiError(408, 'This scan was stopped after 60 s.'),
    }
    render(<HistoryPanel {...props()} />)
    expect(screen.getByRole('alert')).toHaveTextContent('This scan was stopped after 60 s.')
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(mocks.run).toHaveBeenCalledWith(cmp(1), 20, ['EQ'])
  })

  it('draws the grid with a summary line and hands the symbols to the page', () => {
    mocks.state = { phase: 'done', elapsedSeconds: 0, attempt: 1, result: RESULT }
    const onSymbols = vi.fn()
    render(<HistoryPanel {...props({ onSymbols })} />)
    expect(screen.getByRole('button', { name: 'AAA' })).toBeInTheDocument()
    expect(
      screen.getByText(/1 stock matched on at least one of the last 2 days/),
    ).toBeInTheDocument()
    expect(screen.getByText(/3,419 stocks scanned/)).toBeInTheDocument()
    expect(onSymbols).toHaveBeenCalledWith(['AAA'])
  })

  it('opens a stock from the grid', async () => {
    mocks.state = { phase: 'done', elapsedSeconds: 0, attempt: 1, result: RESULT }
    const onOpenStock = vi.fn()
    render(<HistoryPanel {...props({ onOpenStock })} />)
    await userEvent.click(screen.getByRole('button', { name: 'AAA' }))
    expect(onOpenStock).toHaveBeenCalledWith('AAA')
  })
})
