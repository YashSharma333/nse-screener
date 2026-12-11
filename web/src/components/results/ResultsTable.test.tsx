import { act, fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ScanRow } from '@/api/types'
import { ResultsTable, type ResultsTableProps } from './ResultsTable'

// jsdom has no layout: give the scroll container a measurable size so the virtualizer
// (which also gets initialRect) renders a window of rows.
beforeAll(() => {
  Object.defineProperty(HTMLElement.prototype, 'clientHeight', { configurable: true, value: 400 })
  Object.defineProperty(HTMLElement.prototype, 'clientWidth', { configurable: true, value: 800 })
})

function row(i: number, over: Partial<ScanRow> = {}): ScanRow {
  return {
    symbol: `SYM${String(i)}`,
    series: 'EQ',
    close: 100 + i,
    change_1d: i % 2 === 0 ? 1.5 : -2,
    market_cap_crore: 1000 + i,
    values: { rsi_14: i },
    ...over,
  }
}

function props(over: Partial<ResultsTableProps> = {}): ResultsTableProps {
  return {
    rows: [row(1), row(2)],
    valueColumns: ['rsi_14'],
    sort: null,
    onSortChange: vi.fn(),
    onOpenStock: vi.fn(),
    search: '',
    ...over,
  }
}

function symbols(): string[] {
  return screen
    .getAllByRole('row')
    .slice(1)
    .map((r) => within(r).queryByRole('button')?.textContent ?? '')
    .filter(Boolean)
}

describe('ResultsTable', () => {
  afterEach(() => vi.useRealTimers())

  it('shows the fixed columns then the value columns', () => {
    render(<ResultsTable {...props()} />)
    const heads = screen.getAllByRole('columnheader').map((h) => h.textContent)
    expect(heads).toEqual(['Symbol', 'Series', 'Close', '% Change', 'Market cap', 'rsi_14'])
  })

  it('formats the change with a sign and tone, the cap in crore and null as a dash', () => {
    render(
      <ResultsTable
        {...props({ rows: [row(2), row(3, { values: { rsi_14: null }, close: 12.345 })] })}
      />,
    )
    expect(screen.getByText('+1.50%')).toHaveClass('text-emerald-700')
    expect(screen.getByText('−2.00%')).toHaveClass('text-red-700')
    expect(screen.getByText('₹1,002 cr')).toBeInTheDocument()
    expect(screen.getByText('12.35')).toBeInTheDocument()
    expect(screen.getAllByText('—').length).toBeGreaterThan(0)
  })

  it('renders fewer than 100 tr for 3,000 rows', () => {
    const rows = Array.from({ length: 3000 }, (_, i) => row(i))
    const { container } = render(<ResultsTable {...props({ rows })} />)
    const count = container.querySelectorAll('tr').length
    expect(count).toBeGreaterThan(3)
    expect(count).toBeLessThan(100)
    expect(screen.getByRole('table')).toHaveAttribute('aria-rowcount', '3001')
  })

  it('sorts with nulls last in both directions and keeps ties stable', () => {
    const rows = [
      row(1, { close: null }),
      row(2, { close: 5 }),
      row(3, { close: 9 }),
      row(4, { close: 5 }),
    ]
    const { rerender } = render(
      <ResultsTable {...props({ rows, sort: { id: 'close', desc: false } })} />,
    )
    expect(symbols()).toEqual(['SYM2', 'SYM4', 'SYM3', 'SYM1'])
    rerender(<ResultsTable {...props({ rows, sort: { id: 'close', desc: true } })} />)
    expect(symbols()).toEqual(['SYM3', 'SYM2', 'SYM4', 'SYM1'])
  })

  it('sorts by a value column', () => {
    render(<ResultsTable {...props({ sort: { id: 'v:rsi_14', desc: true } })} />)
    expect(symbols()).toEqual(['SYM2', 'SYM1'])
  })

  it('marks aria-sort on the sorted header only', () => {
    render(<ResultsTable {...props({ sort: { id: 'close', desc: true } })} />)
    expect(screen.getByRole('columnheader', { name: /Close/ })).toHaveAttribute(
      'aria-sort',
      'descending',
    )
    expect(screen.getByRole('columnheader', { name: /Symbol/ })).toHaveAttribute(
      'aria-sort',
      'none',
    )
  })

  it('cycles the header click asc, desc, none', async () => {
    const onSortChange = vi.fn()
    const { rerender } = render(<ResultsTable {...props({ onSortChange })} />)
    const click = () => userEvent.click(screen.getByRole('button', { name: /Close/ }))
    await click()
    expect(onSortChange).toHaveBeenLastCalledWith({ id: 'close', desc: false })
    rerender(<ResultsTable {...props({ onSortChange, sort: { id: 'close', desc: false } })} />)
    await click()
    expect(onSortChange).toHaveBeenLastCalledWith({ id: 'close', desc: true })
    rerender(<ResultsTable {...props({ onSortChange, sort: { id: 'close', desc: true } })} />)
    await click()
    expect(onSortChange).toHaveBeenLastCalledWith(null)
  })

  it('filters by symbol search without any API call', () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch')
    render(<ResultsTable {...props({ rows: [row(1), row(2), row(12)], search: 'sym1' })} />)
    expect(symbols()).toEqual(['SYM1', 'SYM12'])
    expect(fetchSpy).not.toHaveBeenCalled()
    fetchSpy.mockRestore()
  })

  it('opens the stock on click and on Enter', async () => {
    const onOpenStock = vi.fn()
    render(<ResultsTable {...props({ onOpenStock })} />)
    await userEvent.click(screen.getByText('₹1,001 cr'))
    expect(onOpenStock).toHaveBeenCalledWith('SYM1')
    onOpenStock.mockClear()
    screen.getByRole('button', { name: 'SYM2' }).focus()
    await userEvent.keyboard('{Enter}')
    expect(onOpenStock).toHaveBeenCalledTimes(1)
    expect(onOpenStock).toHaveBeenCalledWith('SYM2')
  })

  it('opens the hover content after 300 ms, not before, and closes on leave', () => {
    vi.useFakeTimers()
    const hoverSlot = (s: string) => <div>chart for {s}</div>
    render(<ResultsTable {...props({ hoverSlot })} />)
    const sym = screen.getByRole('button', { name: 'SYM1' })
    fireEvent.mouseEnter(sym)
    act(() => void vi.advanceTimersByTime(299))
    expect(screen.queryByText('chart for SYM1')).toBeNull()
    act(() => void vi.advanceTimersByTime(1))
    expect(screen.getByText('chart for SYM1')).toBeInTheDocument()
    fireEvent.mouseLeave(sym)
    expect(screen.queryByText('chart for SYM1')).toBeNull()
  })

  it('cancels a pending hover on leave', () => {
    vi.useFakeTimers()
    const hoverSlot = (s: string) => <div>chart for {s}</div>
    render(<ResultsTable {...props({ hoverSlot })} />)
    const sym = screen.getByRole('button', { name: 'SYM1' })
    fireEvent.mouseEnter(sym)
    act(() => void vi.advanceTimersByTime(200))
    fireEvent.mouseLeave(sym)
    act(() => void vi.advanceTimersByTime(500))
    expect(screen.queryByText('chart for SYM1')).toBeNull()
  })

  it('gives value columns the id v:<name>, so a header click works for odd names', async () => {
    const onSortChange = vi.fn()
    const rows = [row(1, { values: { 'RSI 14': 5 } }), row(2, { values: { 'RSI 14': 9 } })]
    const { rerender } = render(
      <ResultsTable {...props({ rows, valueColumns: ['RSI 14'], onSortChange })} />,
    )
    await userEvent.click(screen.getByRole('button', { name: /RSI 14/ }))
    expect(onSortChange).toHaveBeenLastCalledWith({ id: 'v:RSI 14', desc: false })
    rerender(
      <ResultsTable
        {...props({ rows, valueColumns: ['RSI 14'], sort: { id: 'v:RSI 14', desc: true } })}
      />,
    )
    expect(symbols()).toEqual(['SYM2', 'SYM1'])
  })

  it('a value column named like a built-in does not collide with it', async () => {
    const onSortChange = vi.fn()
    const rows = [
      row(1, { close: 10, values: { close: 99 } }),
      row(2, { close: 20, values: { close: 1 } }),
    ]
    const { rerender } = render(
      <ResultsTable {...props({ rows, valueColumns: ['close'], onSortChange })} />,
    )
    const heads = screen.getAllByRole('columnheader')
    expect(heads).toHaveLength(6)
    await userEvent.click(within(heads[5] as HTMLElement).getByRole('button'))
    expect(onSortChange).toHaveBeenLastCalledWith({ id: 'v:close', desc: false })
    rerender(
      <ResultsTable
        {...props({ rows, valueColumns: ['close'], sort: { id: 'v:close', desc: false } })}
      />,
    )
    expect(symbols()).toEqual(['SYM2', 'SYM1']) // by the value column (1, 99), not the built-in close
    rerender(
      <ResultsTable
        {...props({ rows, valueColumns: ['close'], sort: { id: 'close', desc: false } })}
      />,
    )
    expect(symbols()).toEqual(['SYM1', 'SYM2'])
  })

  it('says so when the search matches no symbol, with the text as plain text', () => {
    render(<ResultsTable {...props({ search: '<b>zz</b>' })} />)
    expect(screen.getByText('No symbol matches "<b>zz</b>".')).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })

  function openHover(left: number, bottom = 100) {
    vi.useFakeTimers()
    const hoverSlot = (s: string) => <div>chart for {s}</div>
    render(<ResultsTable {...props({ hoverSlot })} />)
    const sym = screen.getByRole('button', { name: 'SYM1' })
    sym.getBoundingClientRect = () => ({
      left,
      bottom,
      top: 0,
      right: 0,
      width: 0,
      height: 0,
      x: left,
      y: 0,
      toJSON: () => ({}),
    })
    fireEvent.mouseEnter(sym)
    act(() => void vi.advanceTimersByTime(300))
    return sym
  }

  it('keeps the hover popover inside the viewport', () => {
    openHover(window.innerWidth - 20)
    expect(screen.getByRole('tooltip')).toHaveStyle({
      left: `${String(window.innerWidth - 280 - 10)}px`,
    })
  })

  it('keeps the hover popover off the left edge', () => {
    openHover(-50)
    expect(screen.getByRole('tooltip')).toHaveStyle({ left: '10px' })
  })

  it('links the symbol to the popover and closes it on Escape anywhere', () => {
    const sym = openHover(100)
    const tip = screen.getByRole('tooltip')
    expect(sym).toHaveAttribute('aria-describedby', tip.id)
    fireEvent.keyDown(document.body, { key: 'Escape' })
    expect(screen.queryByRole('tooltip')).toBeNull()
    expect(sym).not.toHaveAttribute('aria-describedby')
  })

  it('closes the popover when the table scrolls', () => {
    openHover(100)
    fireEvent.scroll(screen.getByRole('table').parentElement as HTMLElement)
    expect(screen.queryByRole('tooltip')).toBeNull()
  })
})
