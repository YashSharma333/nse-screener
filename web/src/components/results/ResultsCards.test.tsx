import { act, fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ScanRow } from '@/api/types'
import { ResultsTable, type ResultsTableProps } from './ResultsTable'

type Listener = () => void
let narrow = true
let listeners: Listener[] = []

beforeEach(() => {
  narrow = true
  listeners = []
  window.matchMedia = ((query: string) => ({
    get matches() {
      return narrow
    },
    media: query,
    addEventListener: (_: string, l: Listener) => listeners.push(l),
    removeEventListener: (_: string, l: Listener) => {
      listeners = listeners.filter((x) => x !== l)
    },
  })) as unknown as typeof window.matchMedia
})
afterEach(() => {
  // @ts-expect-error restore jsdom's lack of scrollIntoView
  delete Element.prototype.scrollIntoView
  // @ts-expect-error restore jsdom's lack of matchMedia
  delete window.matchMedia
})

function row(i: number, over: Partial<ScanRow> = {}): ScanRow {
  return {
    symbol: `SYM${String(i)}`,
    series: 'EQ',
    close: 100 + i,
    change_1d: i % 2 === 0 ? 1.5 : -2,
    market_cap_crore: 1000 + i,
    values: {},
    ...over,
  }
}

function props(over: Partial<ResultsTableProps> = {}): ResultsTableProps {
  return {
    rows: [row(1), row(2), row(3)],
    valueColumns: [],
    sort: null,
    onSortChange: vi.fn(),
    onOpenStock: vi.fn(),
    search: '',
    ...over,
  }
}

const names = () =>
  screen
    .getAllByRole('listitem')
    .map((li) => within(li).getByRole('button').getAttribute('data-symbol'))

describe('results as cards on a phone', () => {
  it('shows cards, not the table, on a narrow screen', () => {
    render(<ResultsTable {...props()} />)
    expect(screen.queryByRole('table')).toBeNull()
    expect(screen.getByRole('list')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'SYM2, close ₹102.00, +1.50%' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'SYM1, close ₹101.00, −2.00%' })).toBeInTheDocument()
    expect(screen.getByText('₹1,002 cr')).toBeInTheDocument()
    expect(screen.getByText('+1.50%')).toHaveClass('text-emerald-700')
  })

  it('shows the table on a wide screen and when matchMedia is missing', () => {
    narrow = false
    const { unmount } = render(<ResultsTable {...props()} />)
    expect(screen.getByRole('table')).toBeInTheDocument()
    unmount()
    // @ts-expect-error simulate jsdom without a mock
    delete window.matchMedia
    render(<ResultsTable {...props()} />)
    expect(screen.getByRole('table')).toBeInTheDocument()
  })

  it('switches when the viewport changes', () => {
    render(<ResultsTable {...props()} />)
    expect(screen.queryByRole('table')).toBeNull()
    act(() => {
      narrow = false
      listeners.forEach((l) => {
        l()
      })
    })
    expect(screen.getByRole('table')).toBeInTheDocument()
  })

  it('applies the symbol search; filtered rows get no card', () => {
    render(<ResultsTable {...props({ search: 'sym2' })} />)
    expect(names()).toEqual(['SYM2'])
  })

  it('tapping a card opens the stock', async () => {
    const onOpenStock = vi.fn()
    render(<ResultsTable {...props({ onOpenStock })} />)
    await userEvent.click(screen.getByRole('button', { name: /^SYM3,/ }))
    expect(onOpenStock).toHaveBeenCalledWith('SYM3')
  })

  it('orders cards by the sort and the select and toggle change it', async () => {
    const onSortChange = vi.fn()
    render(<ResultsTable {...props({ sort: { id: 'close', desc: true }, onSortChange })} />)
    expect(names()).toEqual(['SYM3', 'SYM2', 'SYM1'])
    await userEvent.selectOptions(screen.getByLabelText('Sort by'), 'market_cap')
    expect(onSortChange).toHaveBeenCalledWith({ id: 'market_cap', desc: true })
    await userEvent.click(screen.getByRole('button', { name: /Descending/ }))
    expect(onSortChange).toHaveBeenCalledWith({ id: 'close', desc: false })
  })

  it('draws 100 cards, then more on request, and keeps the open symbol drawn', () => {
    const rows = Array.from({ length: 250 }, (_, i) => row(i))
    const { rerender } = render(<ResultsTable {...props({ rows })} />)
    expect(screen.getAllByRole('listitem')).toHaveLength(100)
    fireEvent.click(screen.getByRole('button', { name: /Show more/ }))
    expect(screen.getAllByRole('listitem')).toHaveLength(200)
    rerender(<ResultsTable {...props({ rows, activeSymbol: 'SYM240' })} />)
    expect(screen.getAllByRole('listitem')).toHaveLength(241)
  })

  it('first choice of a column: symbol ascending, numbers biggest first', async () => {
    const onSortChange = vi.fn()
    render(<ResultsTable {...props({ onSortChange })} />)
    const select = screen.getByLabelText('Sort by')
    for (const id of ['close', 'change_1d', 'market_cap']) {
      await userEvent.selectOptions(select, id)
      expect(onSortChange).toHaveBeenLastCalledWith({ id, desc: true })
    }
    await userEvent.selectOptions(select, 'symbol')
    expect(onSortChange).toHaveBeenLastCalledWith({ id: 'symbol', desc: false })
  })

  it('a value-column sort shows a disabled "Another column" and Default order clears it', async () => {
    const onSortChange = vi.fn()
    render(<ResultsTable {...props({ sort: { id: 'v:rsi_14', desc: false }, onSortChange })} />)
    expect(screen.getByRole('option', { name: 'Another column' })).toBeDisabled()
    expect(screen.getByLabelText('Sort by')).toHaveDisplayValue('Another column')
    await userEvent.selectOptions(screen.getByLabelText('Sort by'), 'Default order')
    expect(onSortChange).toHaveBeenCalledWith(null)
  })

  it('shows no "Another column" for a plain sort or none', () => {
    render(<ResultsTable {...props()} />)
    expect(screen.queryByRole('option', { name: 'Another column' })).toBeNull()
  })

  it('goes back to 100 cards when the search or the sort changes, not on a plain re-render', () => {
    const rows = Array.from({ length: 250 }, (_, i) => row(i))
    const { rerender } = render(<ResultsTable {...props({ rows })} />)
    fireEvent.click(screen.getByRole('button', { name: /Show more/ }))
    expect(screen.getAllByRole('listitem')).toHaveLength(200)
    rerender(<ResultsTable {...props({ rows, hoverSlot: () => null })} />)
    expect(screen.getAllByRole('listitem')).toHaveLength(200)
    rerender(<ResultsTable {...props({ rows, sort: { id: 'close', desc: true } })} />)
    expect(screen.getAllByRole('listitem')).toHaveLength(100)
    fireEvent.click(screen.getByRole('button', { name: /Show more/ }))
    rerender(
      <ResultsTable {...props({ rows, sort: { id: 'close', desc: true }, search: 'SYM1' })} />,
    )
    expect(screen.getAllByRole('listitem')).toHaveLength(100)
    expect(screen.getByRole('button', { name: 'Show more (11 left)' })).toBeInTheDocument()
  })

  it('scrolls the open card into view once per symbol, not on a re-sort', () => {
    const scroll = vi.fn()
    // restored in afterEach, so a failing assertion cannot leak the stub into later tests
    Element.prototype.scrollIntoView = scroll
    const rows = [row(1), row(2), row(3)]
    const { rerender } = render(<ResultsTable {...props({ rows })} />)
    expect(scroll).not.toHaveBeenCalled()
    rerender(<ResultsTable {...props({ rows, activeSymbol: 'SYM2' })} />)
    expect(scroll).toHaveBeenCalledTimes(1)
    expect(scroll).toHaveBeenCalledWith({ block: 'nearest' })
    rerender(
      <ResultsTable
        {...props({ rows, activeSymbol: 'SYM2', sort: { id: 'close', desc: true } })}
      />,
    )
    expect(scroll).toHaveBeenCalledTimes(1)
    rerender(<ResultsTable {...props({ rows, activeSymbol: 'SYM3' })} />)
    expect(scroll).toHaveBeenCalledTimes(2)
  })

  it('keeps the card the drawer stepped to drawn after the drawer closes', () => {
    const rows = Array.from({ length: 150 }, (_, i) => row(i))
    const { rerender } = render(<ResultsTable {...props({ rows, activeSymbol: 'SYM50' })} />)
    rerender(<ResultsTable {...props({ rows, activeSymbol: 'SYM130' })} />)
    rerender(<ResultsTable {...props({ rows, activeSymbol: null })} />)
    expect(screen.getByRole('button', { name: /^SYM130,/ })).toBeInTheDocument()
    expect(screen.getAllByRole('listitem')).toHaveLength(131)
  })

  it('disables the direction toggle with a neutral name while no sort is set', () => {
    render(<ResultsTable {...props()} />)
    expect(
      screen.getByRole('button', { name: 'Sort direction (pick a column first)' }),
    ).toBeDisabled()
    expect(screen.queryByRole('button', { name: /Ascending|Descending/ })).toBeNull()
  })

  it('keeps the last card clear of the fixed bottom bar', () => {
    render(<ResultsTable {...props()} />)
    expect(screen.getByRole('list').parentElement).toHaveClass('max-sm:pb-16')
  })

  it('falls back to addListener when MediaQueryList has no addEventListener', () => {
    const add = vi.fn()
    const remove = vi.fn()
    window.matchMedia = (() => ({
      matches: true,
      addListener: add,
      removeListener: remove,
    })) as unknown as typeof window.matchMedia
    const { unmount } = render(<ResultsTable {...props()} />)
    expect(screen.queryByRole('table')).toBeNull()
    expect(add).toHaveBeenCalledTimes(1)
    unmount()
    expect(remove).toHaveBeenCalledTimes(1)
  })
})
