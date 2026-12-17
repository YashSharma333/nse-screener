import { useEffect, useRef, useState, useSyncExternalStore } from 'react'
import type { BacktestEquityResponse } from '@/api/types'
import { formatDay } from '@/format/dates'
import { formatRupees } from '@/format/money'
import { isDark, subscribeTheme, themeOptions } from '@/components/stock/PriceChart'

const HEIGHT = 280

type Chart = ReturnType<typeof import('lightweight-charts').createChart>
type Line = ReturnType<Chart['addSeries']>
interface Handles {
  chart: Chart
  line: Line
}

/** The daily equity of a run as one line. Lightweight Charts is loaded on demand, like the price chart. */
export function EquityChart({ data }: { data: BacktestEquityResponse }) {
  const box = useRef<HTMLDivElement>(null)
  const [handles, setHandles] = useState<Handles | null>(null)
  const [failed, setFailed] = useState(false)
  const dark = useSyncExternalStore(subscribeTheme, isDark)

  useEffect(() => {
    const el = box.current
    if (el === null) return
    let disposed = false
    let chart: Chart | null = null
    void import('lightweight-charts')
      .then(({ createChart, LineSeries }) => {
        if (disposed) return
        const made = createChart(el, {
          autoSize: true,
          layout: { background: { color: 'transparent' }, attributionLogo: false },
        })
        chart = made
        setHandles({
          chart: made,
          line: made.addSeries(LineSeries, {
            color: '#2563eb',
            lineWidth: 2,
            priceLineVisible: false,
          }),
        })
      })
      .catch(() => {
        if (!disposed) setFailed(true)
      })
    return () => {
      disposed = true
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
    handles.line.setData(data.dates.map((time, i) => ({ time, value: data.equity[i] ?? 0 })))
    handles.chart.timeScale().fitContent()
  }, [handles, data])

  const count = data.dates.length
  const first = data.dates[0]
  const last = data.dates[count - 1]
  const summary =
    first === undefined || last === undefined
      ? 'No equity points.'
      : `${String(count)} days from ${formatDay(first)} to ${formatDay(last)}: equity from ₹${formatRupees(data.equity[0] ?? 0)} to ₹${formatRupees(data.equity[count - 1] ?? 0)}, lowest ${formatRupees(Math.min(...data.equity))}, highest ${formatRupees(Math.max(...data.equity))}.`

  return (
    <div className="grid gap-2">
      <div
        ref={box}
        role="img"
        aria-label="Equity curve"
        style={{ height: HEIGHT }}
        className="w-full"
      />
      {failed && (
        <p role="alert" className="text-sm">
          Chart could not load. Reload the page.
        </p>
      )}
      <p className="text-xs text-muted-foreground">{summary}</p>
    </div>
  )
}
