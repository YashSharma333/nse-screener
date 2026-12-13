import type { ScanRow } from '../api/types'
import { toCsv } from './csv'

function row(symbol: string, over: Partial<ScanRow> = {}): ScanRow {
  return {
    symbol,
    series: 'EQ',
    close: 100.5,
    change_1d: -1.25,
    market_cap_crore: 2000,
    values: {},
    ...over,
  }
}

describe('toCsv', () => {
  it('writes the header and CRLF line ends without a BOM', () => {
    const text = toCsv([row('AAA', { values: { rsi: 55 } })], ['rsi'])
    expect(text).toBe(
      'Symbol,Series,Close,% Change,Market cap (₹ cr),rsi\r\nAAA,EQ,100.5,-1.25,2000,55\r\n',
    )
    expect(text.charCodeAt(0)).not.toBe(0xfeff)
  })

  it('quotes a value with a comma and a quote', () => {
    expect(toCsv([row('A,"B"')], [])).toContain('"A,""B"""')
  })

  it('quotes on CR or LF', () => {
    expect(toCsv([row('A\nB')], [])).toContain('"A\nB"')
  })

  it('writes an empty cell for null', () => {
    const text = toCsv([row('AAA', { close: null, values: { rsi: null } })], ['rsi'])
    expect(text).toContain('AAA,EQ,,-1.25,2000,\r\n')
  })

  it('neutralises formula injection in text cells only', () => {
    const text = toCsv([row('=cmd'), row('-x', { change_1d: -3 })], [])
    expect(text).toContain("'=cmd,EQ")
    expect(text).toContain("'-x,EQ,100.5,-3,")
  })
})
