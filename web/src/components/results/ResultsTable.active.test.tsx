import { render } from '@testing-library/react'
import { beforeAll, vi } from 'vitest'
import type { ScanRow } from '@/api/types'
import { ResultsTable } from './ResultsTable'

const writes: number[] = []
beforeAll(() => {
  Object.defineProperty(HTMLElement.prototype, 'clientHeight', { configurable: true, value: 400 })
  Object.defineProperty(HTMLElement.prototype, 'clientWidth', { configurable: true, value: 800 })
  const tops = new WeakMap<object, number>()
  Object.defineProperty(HTMLElement.prototype, 'scrollTop', {
    configurable: true,
    get(this: HTMLElement) {
      return tops.get(this) ?? 0
    },
    set(this: HTMLElement, value: number) {
      writes.push(value)
      tops.set(this, value)
    },
  })
})
beforeEach(() => {
  writes.length = 0
})

const rows: ScanRow[] = Array.from({ length: 300 }, (_, i) => ({
  symbol: `SYM${String(i)}`,
  series: 'EQ',
  close: 100 + i,
  change_1d: 1,
  market_cap_crore: 10,
  values: {},
}))
function table(over: { active: string | null; sort?: { id: string; desc: boolean } | null }) {
  return (
    <ResultsTable
      rows={rows}
      valueColumns={[]}
      sort={over.sort ?? null}
      onSortChange={vi.fn()}
      onOpenStock={vi.fn()}
      search=""
      activeSymbol={over.active}
    />
  )
}

describe('ResultsTable activeSymbol', () => {
  it('scrolls when the active symbol changes, not when the rows are re-sorted', () => {
    const { rerender } = render(table({ active: 'SYM50' }))
    expect(writes).toHaveLength(1)
    rerender(table({ active: 'SYM50', sort: { id: 'close', desc: true } }))
    rerender(table({ active: 'SYM50', sort: { id: 'close', desc: false } }))
    expect(writes).toHaveLength(1)
    rerender(table({ active: 'SYM60', sort: { id: 'close', desc: false } }))
    expect(writes).toHaveLength(2)
  })

  it('does nothing, without error, for a symbol that is not in the rows', () => {
    const { rerender } = render(table({ active: null }))
    rerender(table({ active: 'NOPE' }))
    expect(writes).toEqual([])
  })
})
