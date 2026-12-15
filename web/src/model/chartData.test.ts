import type { StockResponse } from '@/api/types'
import { toCandles, toLine, toVolume } from './chartData'

type Bars = StockResponse['bars']
const bars: Bars = [
  { date: '2026-01-01', open: 10, high: 12, low: 9, close: 11, volume: 100 },
  { date: '2026-01-02', open: 11, high: 12, low: 9, close: null, volume: 50 },
  { date: '2026-01-05', open: 11, high: 13, low: 10, close: 10.5, volume: null },
  { date: '2026-01-06', open: 10, high: 11, low: 9, close: 10, volume: 70 },
]

describe('chartData', () => {
  it('toCandles drops a bar with a null OHLC value', () => {
    expect(toCandles(bars).map((c) => c.time)).toEqual(['2026-01-01', '2026-01-05', '2026-01-06'])
    expect(toCandles(bars)[0]).toEqual({
      time: '2026-01-01',
      open: 10,
      high: 12,
      low: 9,
      close: 11,
    })
  })

  it('toVolume skips a null volume and colours by direction', () => {
    const v = toVolume(bars)
    expect(v.map((x) => x.time)).toEqual(['2026-01-01', '2026-01-02', '2026-01-06'])
    expect(v[0]?.color).not.toBe(v[2]?.color)
    expect(v[1]?.color).toBe(v[2]?.color) // unknown direction falls back to the "down or flat" colour
  })

  it('toLine skips nulls and keeps the dates', () => {
    expect(toLine(bars, [null, 1, 2, null])).toEqual([
      { time: '2026-01-02', value: 1 },
      { time: '2026-01-05', value: 2 },
    ])
  })

  it('drops a bar whose date is not after the previous one (the chart library throws on those)', () => {
    const messy: Bars = [
      { date: '2026-01-02', open: 1, high: 2, low: 1, close: 2, volume: 1 },
      { date: '2026-01-02', open: 1, high: 2, low: 1, close: 2, volume: 1 },
      { date: '2026-01-01', open: 1, high: 2, low: 1, close: 2, volume: 1 },
      { date: '2026-01-05', open: 1, high: 2, low: 1, close: 2, volume: 1 },
    ]
    expect(toCandles(messy).map((c) => c.time)).toEqual(['2026-01-02', '2026-01-05'])
    expect(toVolume(messy).map((c) => c.time)).toEqual(['2026-01-02', '2026-01-05'])
    expect(toLine(messy, [1, 2, 3, 4]).map((c) => c.time)).toEqual(['2026-01-02', '2026-01-05'])
  })
})
