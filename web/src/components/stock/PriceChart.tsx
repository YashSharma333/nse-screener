import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import type { IPriceLine, LineStyle } from 'lightweight-charts'
import type { StockResponse } from '@/api/types'
import { toCandles, toLine, toVolume } from '@/model/chartData'

export interface TradeOverlay {
  entryPrice: number
  entryDate: string
  exitPrice: number | null
  exitDate: string | null
  exitReason: string | null
  initialStop: number | null
  partialExitPrice: number | null
  partialExitDate: string | null
}

export const CHART_HEIGHT = 320

export function subscribeTheme(onChange: () => void): () => void {
  const observer = new MutationObserver(onChange)
  observer.observe(document.documentElement, { attributes: true, attributeFilter: ['class'] })
  return () => {
    observer.disconnect()
  }
}
export const isDark = () => document.documentElement.classList.contains('dark')

/** Text and grid colours for the page's current theme (the `dark` class on <html>). */
export function themeOptions(dark: boolean) {
  return {
    layout: { textColor: dark ? '#d1d5db' : '#374151' },
    grid: {
      vertLines: { color: dark ? '#374151' : '#e5e7eb' },
      horzLines: { color: dark ? '#374151' : '#e5e7eb' },
    },
  }
}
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
export function PriceChart({
  stock,
  busy = false,
  tradeOverlay = null,
}: {
  stock: StockResponse
  busy?: boolean
  tradeOverlay?: TradeOverlay | null
}) {
  const box = useRef<HTMLDivElement>(null)
  const priceLinesRef = useRef<IPriceLine[]>([])
  const [handles, setHandles] = useState<Handles | null>(null)
  const [failed, setFailed] = useState(false)
  const dark = useSyncExternalStore(subscribeTheme, isDark)

  // One chart per mount; it resizes with its container (autoSize) and is removed on unmount.
  useEffect(() => {
    const el = box.current
    if (el === null) return
    let disposed = false
    let chart: Chart | null = null
    void import('lightweight-charts')
      .then(({ createChart, CandlestickSeries, HistogramSeries, LineSeries }) => {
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
      })
      .catch(() => {
        // A blocked or failed download of the chart code: say so instead of an unhandled rejection.
        if (!disposed) setFailed(true)
      })
    return () => {
      disposed = true
      priceLinesRef.current = []
      chart?.remove()
      chart = null
      setHandles(null)
    }
  }, [])

  useEffect(() => {
    handles?.chart.applyOptions(themeOptions(dark))
  }, [handles, dark])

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

  useEffect(() => {
    if (handles === null) return
    for (const old of priceLinesRef.current) {
      handles.candles.removePriceLine(old)
    }
    priceLinesRef.current = []
    if (tradeOverlay === null) return
    let active = true
    void import('lightweight-charts')
      .then(({ LineStyle: LS }) => {
        if (!active) return
        const addLine = (price: number | null, color: string, title: string, style: LineStyle) => {
          if (price === null || !Number.isFinite(price)) return
          const created = handles.candles.createPriceLine({
            price,
            color,
            lineWidth: 1,
            lineStyle: style,
            axisLabelVisible: true,
            title,
          })
          priceLinesRef.current.push(created)
        }
        addLine(tradeOverlay.entryPrice, '#2563eb', 'Entry', LS.Dashed)
        addLine(tradeOverlay.initialStop, '#dc2626', 'SL', LS.Dashed)
        addLine(tradeOverlay.partialExitPrice, '#d97706', 'Partial', LS.Dotted)
        if (tradeOverlay.exitPrice !== null) {
          const won = tradeOverlay.exitPrice >= tradeOverlay.entryPrice
          addLine(tradeOverlay.exitPrice, won ? '#15803d' : '#b91c1c', 'Exit', LS.Dashed)
        }
      })
      .catch(() => {
        // Chart module unavailable; the legend strip below still shows exact trade levels.
      })
    return () => {
      active = false
    }
  }, [handles, tradeOverlay])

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
        aria-label={`Price chart of ${stock.symbol}`}
        aria-busy={busy}
        style={{ height: CHART_HEIGHT }}
        className="w-full"
      />
      {tradeOverlay !== null && (
        <div
          aria-label="Trade price levels"
          className="flex flex-wrap gap-2 text-xs tabular-nums"
        >
          <span className="rounded border border-blue-500/40 bg-blue-500/10 px-2 py-0.5 text-blue-700 dark:text-blue-300">
            {`Entry ${num(tradeOverlay.entryPrice)} (${tradeOverlay.entryDate})`}
          </span>
          {tradeOverlay.initialStop !== null && Number.isFinite(tradeOverlay.initialStop) && (
            <span className="rounded border border-red-500/40 bg-red-500/10 px-2 py-0.5 text-red-700 dark:text-red-300">
              {`Initial SL ${num(tradeOverlay.initialStop)}`}
            </span>
          )}
          {tradeOverlay.partialExitPrice !== null &&
            Number.isFinite(tradeOverlay.partialExitPrice) && (
              <span className="rounded border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-amber-700 dark:text-amber-300">
                {`Partial ${num(tradeOverlay.partialExitPrice)}${tradeOverlay.partialExitDate !== null ? ` (${tradeOverlay.partialExitDate})` : ''}`}
              </span>
            )}
          {tradeOverlay.exitPrice !== null && Number.isFinite(tradeOverlay.exitPrice) && (
            <span
              className={
                tradeOverlay.exitPrice >= tradeOverlay.entryPrice
                  ? 'rounded border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 text-emerald-700 dark:text-emerald-300'
                  : 'rounded border border-red-500/40 bg-red-500/10 px-2 py-0.5 text-red-700 dark:text-red-300'
              }
            >
              {`Exit ${num(tradeOverlay.exitPrice)}${tradeOverlay.exitDate !== null ? ` (${tradeOverlay.exitDate})` : ''}${tradeOverlay.exitReason !== null ? ` · ${tradeOverlay.exitReason.replaceAll('_', ' ')}` : ''}`}
            </span>
          )}
        </div>
      )}
      {failed && (
        <p role="alert" className="text-sm">
          Chart could not load. Reload the page.
        </p>
      )}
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
