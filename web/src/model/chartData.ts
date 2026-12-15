// Shapes the API's bars and indicator lines for the chart. No indicator is computed here.
import type { StockResponse } from '@/api/types'

type Bars = StockResponse['bars']

export const UP_COLOR = '#15803d99'
export const DOWN_COLOR = '#b91c1c99'

/** Bars with their index, keeping only those dated after the one before (the chart library throws on a repeated or earlier time). */
function ordered(bars: Bars): Array<{ bar: Bars[number]; index: number }> {
  const kept: Array<{ bar: Bars[number]; index: number }> = []
  let previous = ''
  bars.forEach((bar, index) => {
    if (bar.date > previous) {
      kept.push({ bar, index })
      previous = bar.date
    }
  })
  return kept
}

/** Candles; a bar with a null open, high, low or close is dropped. */
export function toCandles(
  bars: Bars,
): Array<{ time: string; open: number; high: number; low: number; close: number }> {
  return ordered(bars).flatMap(({ bar: b }) =>
    b.open === null || b.high === null || b.low === null || b.close === null
      ? []
      : [{ time: b.date, open: b.open, high: b.high, low: b.low, close: b.close }],
  )
}

/** Volume bars, green when the day closed above its open, red otherwise; a null volume is skipped. */
export function toVolume(bars: Bars): Array<{ time: string; value: number; color: string }> {
  return ordered(bars).flatMap(({ bar: b }) =>
    b.volume === null
      ? []
      : [
          {
            time: b.date,
            value: b.volume,
            color: b.open !== null && b.close !== null && b.close > b.open ? UP_COLOR : DOWN_COLOR,
          },
        ],
  )
}

/** One indicator line: `values[i]` belongs to `bars[i]` (the API keeps them the same length); nulls are skipped. */
export function toLine(
  bars: Bars,
  values: Array<number | null>,
): Array<{ time: string; value: number }> {
  return ordered(bars).flatMap(({ bar: b, index }) => {
    const value = values[index]
    return value === null || value === undefined ? [] : [{ time: b.date, value }]
  })
}
