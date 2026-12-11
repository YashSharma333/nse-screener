import { decodeState, encodeState } from './urlState'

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
})
