// Shapes the API's bars and indicator lines for the chart. No indicator is computed here.
import type { StockResponse } from '@/api/types'

type Bars = StockResponse['bars']

export const UP_COLOR = '#15803d99'
export const DOWN_COLOR = '#b91c1c99'

/** Candles; a bar with a null open, high, low or close is dropped. */
export function toCandles(
  bars: Bars,
): Array<{ time: string; open: number; high: number; low: number; close: number }> {
  return bars.flatMap((b) =>
    b.open === null || b.high === null || b.low === null || b.close === null
      ? []
      : [{ time: b.date, open: b.open, high: b.high, low: b.low, close: b.close }],
  )
}

/** Volume bars, green when the day closed above its open, red otherwise; a null volume is skipped. */
export function toVolume(bars: Bars): Array<{ time: string; value: number; color: string }> {
  return bars.flatMap((b) =>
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
  return bars.flatMap((b, i) => {
    const value = values[i]
    return value === null || value === undefined ? [] : [{ time: b.date, value }]
  })
}
