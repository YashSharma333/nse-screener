import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { HistoryResponse } from '@/api/types'
import { HistoryGrid } from './HistoryGrid'

function data(over: Partial<HistoryResponse> = {}): HistoryResponse {
  return {
    data_date: '2026-12-16',
    days: ['2026-12-14', '2026-12-15', '2026-12-16'],
    counts: [1, 2, 2],
    rows: [
      { symbol: 'AAA', series: 'EQ', days_hit: [0, 1, 2] },
      { symbol: 'BBB', series: 'SM', days_hit: [1, 2] },
    ],
    total_stocks: 2,
    truncated: false,
    stocks_scanned: 3419,
    seconds: 0.4,
    ...over,
  }
}

describe('HistoryGrid', () => {
  it('has a header per day with its date and count, and a row per stock', () => {
    render(<HistoryGrid data={data()} onOpen={vi.fn()} />)
    const headers = screen.getAllByRole('columnheader')
    expect(headers.map((h) => h.textContent)).toEqual(['Stock', '14 Dec1', '15 Dec2', '16 Dec2'])
    expect(screen.getAllByRole('row')).toHaveLength(3) // header + two stocks
  })

  it('labels a hit for a screen reader and leaves a miss empty', () => {
    render(<HistoryGrid data={data()} onOpen={vi.fn()} />)
    expect(screen.getByText('BBB matched on Tue 15 Dec 2026')).toBeInTheDocument()
    expect(screen.queryByText('BBB matched on Mon 14 Dec 2026')).not.toBeInTheDocument()
    expect(screen.getByText('AAA matched on Mon 14 Dec 2026')).toBeInTheDocument()
  })

  it('shows the series next to the symbol', () => {
    render(<HistoryGrid data={data()} onOpen={vi.fn()} />)
    const row = screen.getByRole('row', { name: /BBB/ })
    expect(within(row).getByText('SM')).toBeInTheDocument()
  })

  it('says how many stocks were cut when the answer was truncated', () => {
    render(
      <HistoryGrid
        data={data({ truncated: true, total_stocks: 1204, counts: [900, 800, 700] })}
        onOpen={vi.fn()}
      />,
    )
    expect(screen.getByText('Showing 2 of 1,204 stocks (most days first).')).toBeInTheDocument()
    expect(screen.getAllByRole('columnheader')[1]?.textContent).toBe('14 Dec900')
  })

  it('keeps the day headers and says so when nothing matched', () => {
    render(
      <HistoryGrid
        data={data({ rows: [], counts: [0, 0, 0], total_stocks: 0 })}
        onOpen={vi.fn()}
      />,
    )
    expect(screen.getByText('No stock matched on these days.')).toBeInTheDocument()
    expect(screen.getAllByRole('columnheader')).toHaveLength(4)
  })

  it('opens the stock when its symbol is pressed', async () => {
    const onOpen = vi.fn()
    render(<HistoryGrid data={data()} onOpen={onOpen} />)
    await userEvent.click(screen.getByRole('button', { name: 'BBB' }))
    expect(onOpen).toHaveBeenCalledWith('BBB')
  })

  it('scrolls inside its own box and keeps the symbol column in place', () => {
    const { container } = render(<HistoryGrid data={data()} onOpen={vi.fn()} />)
    expect(container.querySelector('.overflow-x-auto')).not.toBeNull()
    const first = screen.getAllByRole('columnheader')[0]
    expect(first?.className).toContain('sticky')
    expect(first?.className).toContain('left-0')
    const symbolCell = screen.getByRole('button', { name: 'AAA' }).closest('th,td')
    expect(symbolCell?.className).toContain('sticky')
  })

  it('marks the open stock', () => {
    render(<HistoryGrid data={data()} onOpen={vi.fn()} activeSymbol="AAA" />)
    expect(screen.getByRole('button', { name: 'AAA' })).toHaveAttribute('aria-current', 'true')
    expect(screen.getByRole('button', { name: 'BBB' })).not.toHaveAttribute('aria-current')
  })
})
