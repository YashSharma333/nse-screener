import type { ScanRow } from '../api/types'
import { filterRows, seriesCounts } from './universe'

function row(symbol: string, series: string, cap: number | null): ScanRow {
  return { symbol, series, close: 10, change_1d: 1, market_cap_crore: cap, values: {} }
}

const rows = [row('A', 'EQ', 5000), row('B', 'EQ', 500), row('C', 'EQ', null), row('D', 'BE', 9000)]

describe('filterRows', () => {
  it('keeps EQ rows with cap >= min and drops a null cap', () => {
    const out = filterRows(rows, { series: ['EQ'], minMarketCapCrore: 1000 })
    expect(out.map((r) => r.symbol)).toEqual(['A'])
  })

  it('keeps the null-cap row when no minimum is set', () => {
    const out = filterRows(rows, { series: ['EQ'], minMarketCapCrore: null })
    expect(out.map((r) => r.symbol)).toEqual(['A', 'B', 'C'])
  })

  it('an empty selection keeps no rows', () => {
    expect(filterRows(rows, { series: [], minMarketCapCrore: null })).toEqual([])
  })

  it('keeps a row exactly at the minimum', () => {
    expect(filterRows(rows, { series: ['EQ'], minMarketCapCrore: 500 })).toHaveLength(2)
  })
})

describe('seriesCounts', () => {
  it('gives matches 0 for a series with no rows and sorts by scanned then name', () => {
    const out = seriesCounts(rows, { EQ: 2000, SM: 383, BE: 383 })
    expect(out).toEqual([
      { series: 'EQ', matches: 3, scanned: 2000 },
      { series: 'BE', matches: 1, scanned: 383 },
      { series: 'SM', matches: 0, scanned: 383 },
    ])
  })
})
