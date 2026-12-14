import { useEffect, useRef, useState } from 'react'
import type { StockResponse } from '@/api/types'
import { toCandles, toLine, toVolume } from '@/model/chartData'

export const CHART_HEIGHT = 320
const TABLE_ROWS = 10

type Chart = ReturnType<typeof import('lightweight-charts').createChart>
interface Handles {
  chart: Chart
  candles: ReturnType<Chart['addSeries']>
  volume: ReturnType<Chart['addSeries']>
  sma50: ReturnType<Chart['addSeries']>
  sma200: ReturnType<Chart['addSeries']>
  ema20: ReturnType<Chart['addSeries']>
}

function num(n: number): string {
  return n.toLocaleString('en-IN', { maximumFractionDigits: 2 })
}

/** Candles, volume and the 50/200-day SMA and 20-day EMA lines, all drawn from the API's numbers. Lightweight Charts loads on demand. */
export function PriceChart({ stock }: { stock: StockResponse }) {
  const box = useRef<HTMLDivElement>(null)
  const [handles, setHandles] = useState<Handles | null>(null)

  // One chart per mount; it resizes with its container (autoSize) and is removed on unmount.
  useEffect(() => {
    const el = box.current
    if (el === null) return
    let disposed = false
    let chart: Chart | null = null
    void import('lightweight-charts').then(
      ({ createChart, CandlestickSeries, HistogramSeries, LineSeries }) => {
        if (disposed) return
        const made = createChart(el, {
          autoSize: true,
          layout: { background: { color: 'transparent' }, attributionLogo: false },
        })
        chart = made
        const line = (color: string) =>
          made.addSeries(LineSeries, {
            color,
            lineWidth: 1,
            priceLineVisible: false,
            lastValueVisible: false,
          })
        const volume = made.addSeries(HistogramSeries, {
          priceFormat: { type: 'volume' },
          priceScaleId: '',
        })
        volume.priceScale().applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } })
        setHandles({
          chart: made,
          candles: made.addSeries(CandlestickSeries, {
            upColor: '#15803d',
            downColor: '#b91c1c',
            wickUpColor: '#15803d',
            wickDownColor: '#b91c1c',
          }),
          volume,
          sma50: line('#2563eb'),
          sma200: line('#9333ea'),
          ema20: line('#d97706'),
        })
      },
    )
    return () => {
      disposed = true
      chart?.remove()
      chart = null
      setHandles(null)
    }
  }, [])

  useEffect(() => {
    if (handles === null) return
    const { bars, indicators } = stock
    handles.candles.setData(toCandles(bars))
    handles.volume.setData(toVolume(bars))
    handles.sma50.setData(toLine(bars, indicators.sma_50))
    handles.sma200.setData(toLine(bars, indicators.sma_200))
    handles.ema20.setData(toLine(bars, indicators.ema_20))
    handles.chart.timeScale().fitContent()
  }, [handles, stock])

  const bars = stock.bars
  const closes = bars.flatMap((b) => (b.close === null ? [] : [b.close]))
  const first = bars[0]
  const last = bars[bars.length - 1]
  const summary =
    closes.length === 0 || first === undefined || last === undefined
      ? `No price bars for ${stock.symbol}.`
      : `${stock.symbol}, ${String(bars.length)} days from ${first.date} to ${last.date}: close ${num(closes[0] ?? 0)} to ${num(closes[closes.length - 1] ?? 0)}, lowest close ${num(Math.min(...closes))}, highest close ${num(Math.max(...closes))}. Lines: 50-day and 200-day average, 20-day exponential average.`

  return (
    <div className="grid gap-2">
      <div
        ref={box}
        role="img"
        aria-label={summary}
        style={{ height: CHART_HEIGHT }}
        className="w-full"
      />
      <p className="text-xs text-muted-foreground">{summary}</p>
      <details className="text-xs">
        <summary className="cursor-pointer">{`Show the last ${String(TABLE_ROWS)} days as a table`}</summary>
        <table className="mt-2 w-full">
          <caption className="sr-only">{`Latest bars of ${stock.symbol}`}</caption>
          <thead>
            <tr>
              {['Date', 'Open', 'High', 'Low', 'Close', 'Volume'].map((h) => (
                <th key={h} scope="col" className="px-1 text-right font-medium first:text-left">
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {bars.slice(-TABLE_ROWS).map((b) => (
              <tr key={b.date}>
                <th scope="row" className="px-1 text-left font-normal">
                  {b.date}
                </th>
                {[b.open, b.high, b.low, b.close, b.volume].map((v, i) => (
                  <td key={i} className="px-1 text-right tabular-nums">
                    {v === null ? '—' : num(v)}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </details>
    </div>
  )
}
