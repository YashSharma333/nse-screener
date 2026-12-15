import { useEffect, useRef, useState } from 'react'
import { useStockPreview } from '@/api/hooks'

export const CHART_WIDTH = 260
export const CHART_HEIGHT = 120

/** 63-day close line for the hover popover. Lightweight Charts is loaded on demand, never at start-up. */
export function HoverChart({ symbol }: { symbol: string }) {
  const { data, isPending, isError } = useStockPreview(symbol)
  const box = useRef<HTMLDivElement>(null)
  const [failed, setFailed] = useState(false)
  const closes = data?.bars

  useEffect(() => {
    const el = box.current
    if (el === null || closes === undefined || closes.length === 0) return
    let disposed = false
    let remove: (() => void) | null = null
    void import('lightweight-charts')
      .then(({ createChart, LineSeries }) => {
        if (disposed) return
        const chart = createChart(el, {
          width: CHART_WIDTH,
          height: CHART_HEIGHT,
          layout: { background: { color: 'transparent' }, attributionLogo: false },
          rightPriceScale: { visible: false },
          timeScale: { visible: false },
          grid: { vertLines: { visible: false }, horzLines: { visible: false } },
          handleScroll: false,
          handleScale: false,
          crosshair: { vertLine: { visible: false }, horzLine: { visible: false } },
        })
        const line = chart.addSeries(LineSeries, { lineWidth: 2, priceLineVisible: false })
        line.setData(
          closes.flatMap((b) => (b.close === null ? [] : [{ time: b.date, value: b.close }])),
        )
        chart.timeScale().fitContent()
        remove = () => {
          chart.remove()
        }
      })
      .catch(() => {
        if (!disposed) setFailed(true)
      })
    return () => {
      disposed = true
      remove?.()
    }
  }, [closes])

  if (failed)
    return (
      <p role="alert" className="text-sm">
        Chart could not load.
      </p>
    )
  if (isPending) return <p className="text-sm text-muted-foreground">Loading chart…</p>
  if (isError || closes === undefined || closes.length === 0) {
    return <p className="text-sm text-muted-foreground">No chart for {symbol}.</p>
  }
  return (
    <div
      ref={box}
      role="img"
      aria-label={`Last 63 days close, ${symbol}`}
      style={{ width: CHART_WIDTH, height: CHART_HEIGHT }}
    />
  )
}
