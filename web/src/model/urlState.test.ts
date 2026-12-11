import { decodeState, encodeState, formatSort, parseSort } from './urlState'

const DEFAULTS = { series: [], minCap: null, search: '', sort: null }

describe('urlState', () => {
  it('encodes the default state as an empty string', () => {
    expect(encodeState(DEFAULTS)).toBe('')
  })

  it('round-trips a full state', () => {
    const s = { series: ['EQ', 'SM'], minCap: 1000, search: 'TATA & co', sort: 'market_cap:desc' }
    const q = encodeState(s)
    expect(q.startsWith('?')).toBe(true)
    expect(decodeState(q)).toEqual(s)
  })

  it('returns the defaults for a hostile series', () => {
    expect(decodeState('?series=<script>')).toEqual(DEFAULTS)
  })

  it('ignores invalid parts and keeps valid ones', () => {
    const got = decodeState('?series=EQ,bad!,SM&minCap=-5&sort=x:up&search=ok')
    expect(got).toEqual({ series: ['EQ', 'SM'], minCap: null, search: 'ok', sort: null })
    expect(decodeState('?minCap=abc').minCap).toBeNull()
    expect(decodeState('?minCap=250').minCap).toBe(250)
  })

  it('limits series to 20 and search to 40 chars', () => {
    const many = Array.from({ length: 30 }, (_, i) => `S${String(i)}`).join(',')
    expect(decodeState(`?series=${many}`).series).toHaveLength(20)
    expect(decodeState(`?search=${'a'.repeat(60)}`).search).toHaveLength(40)
  })

  it('round-trips a sort on a value column whose name has spaces and a colon', () => {
    const s = { ...DEFAULTS, sort: 'v:RSI 14: x:desc' }
    expect(decodeState(encodeState(s)).sort).toBe('v:RSI 14: x:desc')
    expect(parseSort('v:RSI 14: x:desc')).toEqual({ id: 'v:RSI 14: x', desc: true })
    expect(formatSort({ id: 'market_cap', desc: false })).toBe('market_cap:asc')
    expect(formatSort(null)).toBeNull()
  })
  it('accepts built-in ids and v: ids, ignores everything else', () => {
    expect(decodeState('?sort=close:asc').sort).toBe('close:asc')
    expect(decodeState('?sort=v:Volume x:asc').sort).toBe('v:Volume x:asc')
    expect(decodeState('?sort=<script>')).toEqual(DEFAULTS)
    expect(decodeState('?sort=nope:asc').sort).toBeNull()
    expect(decodeState('?sort=close:up').sort).toBeNull()
    expect(decodeState(`?sort=v:${'a'.repeat(90)}:asc`).sort).toBeNull()
    expect(decodeState('?sort=v:a%00b:asc').sort).toBeNull()
    expect(decodeState('?sort=v%3Aok%20x:desc').sort).toBe('v:ok x:desc')
  })
})
