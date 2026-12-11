import { explainZero } from './explainZero'

const partCounts = {
  '': { EQ: 10, SM: 0, ST: 0 },
  '0': { EQ: 1002, SM: 2, ST: 0 },
  '1': { EQ: 900, SM: 300, ST: 80 },
}
const lines = [
  { path: '0', text: '20-day avg volume > 2,50,000', on: true },
  { path: '1', text: 'close > 10', on: true },
]
const base = {
  partCounts,
  seriesStocks: { EQ: 2433, SM: 383, ST: 83 },
  selectedSeries: ['SM', 'ST'],
  lines,
  matchesInSelection: 0,
}

describe('explainZero', () => {
  it('names the rule that removed the selected series', () => {
    const r = explainZero(base)
    expect(r?.blockers).toEqual([
      { path: '0', text: lines[0]?.text, series: 'SM', passing: 2, scanned: 383 },
      { path: '0', text: lines[0]?.text, series: 'ST', passing: 0, scanned: 83 },
    ])
    expect(r?.headline).toBe(
      'No SM or ST stocks match. "20-day avg volume > 2,50,000" is passed by 2 of 383 SM stocks and 0 of 83 ST stocks. Switch that rule off to include them.',
    )
  })
  it('returns null when there are matches', () => {
    expect(explainZero({ ...base, matchesInSelection: 5 })).toBeNull()
  })
  it('says no stocks traded when nothing was scanned', () => {
    const r = explainZero({ ...base, seriesStocks: {} })
    expect(r?.headline).toBe('No stocks of the selected series traded on this day.')
    expect(r?.blockers).toEqual([])
  })
  it('never names a switched-off rule', () => {
    const r = explainZero({
      ...base,
      lines: [{ path: '0', text: 'off rule', on: false }, ...lines.slice(1)],
    })
    expect(r?.blockers.map((b) => b.path)).toEqual(['1', '1'])
    expect(r?.headline).not.toContain('off rule')
  })
  it('takes the smallest count when none is zero and treats absent counts as 0', () => {
    const r = explainZero({
      ...base,
      selectedSeries: ['SM'],
      partCounts: { '0': { SM: 9 }, '1': { SM: 4 } },
    })
    expect(r?.blockers[0]).toMatchObject({ path: '1', passing: 4 })
    const r2 = explainZero({ ...base, selectedSeries: ['SM'], partCounts: { '0': { SM: 9 } } })
    expect(r2?.blockers[0]).toMatchObject({ path: '1', passing: 0 })
  })
  it('lists a different blocker rule of another series as an extra sentence', () => {
    const r = explainZero({
      ...base,
      partCounts: { '0': { SM: 0, ST: 50 }, '1': { SM: 300, ST: 0 } },
    })
    expect(r?.headline).toBe(
      'No SM or ST stocks match. "20-day avg volume > 2,50,000" is passed by 0 of 383 SM stocks. Switch that rule off to include them. "close > 10" is passed by 0 of 83 ST stocks. Switch that rule off to include them.',
    )
  })
  it('only considers compare parts when a predicate is given', () => {
    const r = explainZero({ ...base, isCompare: (p) => p === '1' })
    expect(r?.blockers.every((b) => b.path === '1')).toBe(true)
  })
  it('adds the scanned counts when no blocker is found', () => {
    const r = explainZero({ ...base, lines: [] })
    expect(r?.blockers).toEqual([])
    expect(r?.headline).toBe(
      'No SM or ST stocks match. 383 SM stocks and 83 ST stocks were scanned.',
    )
    const r2 = explainZero({
      ...base,
      seriesStocks: { SM: 250000 },
      isCompare: () => false,
    })
    expect(r2?.headline).toBe(
      'No SM or ST stocks match. 2,50,000 SM stocks and 0 ST stocks were scanned.',
    )
  })
  it('says no series selected for an empty selection', () => {
    const r = explainZero({ ...base, selectedSeries: [] })
    expect(r).toEqual({ headline: 'No series selected.', blockers: [] })
  })
})
