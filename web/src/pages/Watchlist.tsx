import { useEffect, useRef, useState } from 'react'
import { ApiError } from '@/api/errors'
import { useStock } from '@/api/useStock'
import { HoverChart } from '@/components/results/HoverChart'
import { StockDrawer } from '@/components/stock/StockDrawer'
import { Button } from '@/components/ui/button'
import { formatChange } from '@/format/percent'
import { useInView } from '@/hooks/useInView'
import { cn } from '@/lib/utils'
import { useWatchlist } from '@/store/watchlist'

const HOVER_DELAY_MS = 300
const TONE = {
  up: 'text-emerald-700 dark:text-emerald-400',
  down: 'text-red-700 dark:text-red-400',
  flat: 'text-muted-foreground',
  none: 'text-muted-foreground',
} as const

function Row({
  symbol,
  onOpen,
  onRemove,
}: {
  symbol: string
  onOpen: () => void
  onRemove: () => void
}) {
  const { ref, inView } = useInView<HTMLLIElement>()
  // Only rows that have been on screen ask the API (63 days: close and % change).
  const stock = useStock(symbol, 63, inView)
  const [hovering, setHovering] = useState(false)
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  function stop() {
    if (timer.current !== null) clearTimeout(timer.current)
    timer.current = null
    setHovering(false)
  }
  function start() {
    stop()
    timer.current = setTimeout(() => {
      setHovering(true)
    }, HOVER_DELAY_MS)
  }
  useEffect(
    () => () => {
      if (timer.current !== null) clearTimeout(timer.current)
    },
    [],
  )

  const noData = stock.isError && stock.error instanceof ApiError && stock.error.status === 404
  const close = stock.data?.bars[stock.data.bars.length - 1]?.close ?? null
  const change = formatChange(stock.data?.facts.change_1d ?? null)
  return (
    <li ref={ref} className="relative flex items-center gap-3 border-t px-3 py-2 first:border-t-0">
      <button
        type="button"
        className="rounded font-medium underline-offset-2 hover:underline focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
        onClick={onOpen}
        onMouseEnter={start}
        onMouseLeave={stop}
        onFocus={start}
        onBlur={stop}
        onKeyDown={(e) => {
          if (e.key === 'Escape') stop()
        }}
      >
        {symbol}
      </button>
      <span className="ml-auto text-sm tabular-nums">
        {noData ? (
          <span className="text-muted-foreground">no data</span>
        ) : stock.isError ? (
          <span className="text-muted-foreground">could not load</span>
        ) : close === null ? (
          <span className="text-muted-foreground">{stock.data === undefined ? '…' : '—'}</span>
        ) : (
          `₹${close.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
        )}
      </span>
      {close !== null && (
        <span className={cn('w-20 text-right text-sm tabular-nums', TONE[change.tone])}>
          {change.text}
        </span>
      )}
      <Button
        type="button"
        variant="ghost"
        size="sm"
        aria-label={`Remove ${symbol}`}
        onClick={onRemove}
      >
        Remove
      </Button>
      {hovering && !noData && (
        <div className="absolute top-full left-3 z-20 rounded-lg border bg-popover p-2 shadow-md">
          <HoverChart symbol={symbol} />
        </div>
      )}
    </li>
  )
}

export default function Watchlist() {
  const watchlist = useWatchlist()
  const [asking, setAsking] = useState(false)
  const [open, setOpen] = useState<string | null>(null)
  const { symbols } = watchlist
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 className="text-xl font-semibold">Watchlist</h1>
        {symbols.length > 0 && !asking && (
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              setAsking(true)
            }}
          >
            Clear all
          </Button>
        )}
      </div>
      {asking && symbols.length > 0 && (
        <div
          role="alertdialog"
          aria-label="Clear the watchlist"
          className="flex flex-wrap items-center gap-2 rounded-lg border p-3 text-sm"
        >
          <p>{`Remove all ${String(symbols.length)} symbols from the watchlist?`}</p>
          <Button
            size="sm"
            onClick={() => {
              watchlist.clear()
              setAsking(false)
            }}
          >
            Yes, clear all
          </Button>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              setAsking(false)
            }}
          >
            Cancel
          </Button>
        </div>
      )}
      {watchlist.problem !== null && (
        <p role="status" className="text-sm">
          {watchlist.problem}
        </p>
      )}
      {symbols.length === 0 ? (
        <p className="text-sm">Star a stock in its drawer to keep it here.</p>
      ) : (
        <ul className="rounded-lg border">
          {symbols.map((symbol) => (
            <Row
              key={symbol}
              symbol={symbol}
              onOpen={() => {
                setOpen(symbol)
              }}
              onRemove={() => {
                watchlist.toggle(symbol)
              }}
            />
          ))}
        </ul>
      )}
      <StockDrawer
        symbol={open}
        condition={null}
        symbols={[...symbols]}
        onSymbolChange={setOpen}
        onClose={() => {
          setOpen(null)
        }}
      />
    </div>
  )
}
