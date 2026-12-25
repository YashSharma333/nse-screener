import { useEffect, useId, useRef, useState, type RefObject } from 'react'
import { ApiError } from '@/api/errors'
import { isValidSymbol, useStock } from '@/api/useStock'
import { HoverChart } from '@/components/results/HoverChart'
import { StockDrawer } from '@/components/stock/StockDrawer'
import { Button } from '@/components/ui/button'
import { formatPrice } from '@/format/money'
import { formatChange } from '@/format/percent'
import { useInView } from '@/hooks/useInView'
import { escapeAttr } from '@/lib/dom'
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
  quietFocus,
}: {
  symbol: string
  onOpen: () => void
  onRemove: () => void
  /** True just after the drawer closed: focus that comes back to a row is not a request for its chart. */
  quietFocus: RefObject<boolean>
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
  // Escape closes the chart however it was opened (a mouse leaves focus elsewhere).
  useEffect(() => {
    if (!hovering) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setHovering(false)
    }
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('keydown', onKey)
    }
  }, [hovering])

  const valid = isValidSymbol(symbol)
  const noData = stock.isError && stock.error instanceof ApiError && stock.error.status === 404
  const close = stock.data?.bars[stock.data.bars.length - 1]?.close ?? null
  const change = formatChange(stock.data?.facts.change_1d ?? null)
  return (
    <li ref={ref} className="relative flex items-center gap-3 border-t px-3 py-2 first:border-t-0">
      <button
        type="button"
        className="rounded font-medium underline-offset-2 hover:underline focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
        data-symbol={symbol}
        onClick={onOpen}
        onMouseEnter={start}
        onMouseLeave={stop}
        onFocus={() => {
          if (!quietFocus.current) start()
        }}
        onBlur={stop}
        onKeyDown={(e) => {
          if (e.key === 'Escape') stop()
        }}
      >
        {symbol}
      </button>
      <span className="ml-auto text-sm tabular-nums">
        {!valid ? (
          <span className="text-muted-foreground">invalid symbol</span>
        ) : noData ? (
          <span className="text-muted-foreground">no data</span>
        ) : stock.isError ? (
          <>
            <span className="text-muted-foreground">could not load</span>{' '}
            <Button
              type="button"
              variant="outline"
              size="sm"
              aria-label={`Retry ${symbol}`}
              onClick={() => {
                void stock.refetch()
              }}
            >
              Retry
            </Button>
          </>
        ) : close === null ? (
          <span className="text-muted-foreground">{stock.data === undefined ? '…' : '—'}</span>
        ) : (
          formatPrice(close)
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
      {hovering && valid && !noData && (
        <div className="absolute top-full left-3 z-20 rounded-lg border bg-popover p-2 shadow-md">
          <HoverChart symbol={symbol} />
        </div>
      )}
    </li>
  )
}

type FocusTarget = { kind: 'clear' } | { kind: 'heading' } | { kind: 'symbol'; symbol: string }

/** How long after the drawer closes a row focus counts as "returned", not "asked for". */
const QUIET_FOCUS_MS = 1000

export default function Watchlist() {
  const watchlist = useWatchlist()
  const [asking, setAsking] = useState(false)
  const [open, setOpen] = useState<string | null>(null)
  const { symbols } = watchlist
  const heading = useRef<HTMLHeadingElement>(null)
  const clearButton = useRef<HTMLButtonElement>(null)
  const cancelButton = useRef<HTMLButtonElement>(null)
  const list = useRef<HTMLUListElement>(null)
  const quietFocus = useRef(false)
  const quietTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const focusAfter = useRef<FocusTarget | null>(null)
  useEffect(
    () => () => {
      if (quietTimer.current !== null) clearTimeout(quietTimer.current)
    },
    [],
  )
  // An emptied list closes the confirm (adjusted while rendering, so it cannot come back later).
  if (asking && symbols.length === 0) setAsking(false)

  // Focus follows what the user just did: into the confirm, back out of it, past a removed row.
  useEffect(() => {
    if (asking) cancelButton.current?.focus()
  }, [asking])
  useEffect(() => {
    const target = focusAfter.current
    if (target === null) return
    focusAfter.current = null
    const row =
      target.kind === 'symbol'
        ? list.current?.querySelector<HTMLElement>(
            `button[data-symbol="${escapeAttr(target.symbol)}"]`,
          )
        : null
    const button = target.kind === 'clear' ? clearButton.current : row
    ;(button ?? heading.current)?.focus()
  }, [asking, symbols])

  function closeConfirm(clear: boolean) {
    if (clear) watchlist.clear()
    focusAfter.current = { kind: clear ? 'heading' : 'clear' }
    setAsking(false)
  }
  function removeRow(symbol: string) {
    const at = symbols.indexOf(symbol)
    const next = symbols[at + 1] ?? symbols[at - 1]
    focusAfter.current = next === undefined ? { kind: 'heading' } : { kind: 'symbol', symbol: next }
    watchlist.remove(symbol)
  }
  const count = symbols.length
  const questionId = useId()
  // The list the drawer walks: kept as it was when opened, so unstarring the open symbol inside the
  // drawer does not strand it.
  const [drawerList, setDrawerList] = useState<string[]>([])
  function neighbourStillListed(shown: string): string | null {
    if (symbols.includes(shown)) return null
    const at = drawerList.indexOf(shown)
    const after = drawerList.slice(at + 1)
    const before = drawerList.slice(0, Math.max(at, 0)).reverse()
    return [...after, ...before].find((s) => symbols.includes(s)) ?? null
  }

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-3">
        <h1 ref={heading} tabIndex={-1} className="text-xl font-semibold outline-none">
          Watchlist
        </h1>
        {watchlist.synced && (
          <span className="text-xs text-muted-foreground">Synced to your account</span>
        )}
        {count > 0 && !asking && (
          <Button
            ref={clearButton}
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
      {asking && count > 0 && (
        // An alertdialog is interactive by its role; the lint rule does not know that.
        // eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions
        <div
          role="alertdialog"
          aria-label="Clear the watchlist"
          aria-describedby={questionId}
          className="flex flex-wrap items-center gap-2 rounded-lg border p-3 text-sm"
          onKeyDown={(e) => {
            if (e.key === 'Escape') closeConfirm(false)
          }}
        >
          <p
            id={questionId}
          >{`Remove all ${String(count)} ${count === 1 ? 'symbol' : 'symbols'} from the watchlist?`}</p>
          <Button
            size="sm"
            onClick={() => {
              closeConfirm(true)
            }}
          >
            Yes, clear all
          </Button>
          <Button
            ref={cancelButton}
            size="sm"
            variant="outline"
            onClick={() => {
              closeConfirm(false)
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
      {count === 0 ? (
        <p className="text-sm">Star a stock in its drawer to keep it here.</p>
      ) : (
        <ul ref={list} className="rounded-lg border">
          {symbols.map((symbol) => (
            <Row
              key={symbol}
              symbol={symbol}
              quietFocus={quietFocus}
              onOpen={() => {
                setDrawerList([...symbols])
                setOpen(symbol)
              }}
              onRemove={() => {
                removeRow(symbol)
              }}
            />
          ))}
        </ul>
      )}
      <StockDrawer
        symbol={open}
        condition={null}
        symbols={drawerList}
        listName="list"
        fallbackFocus={neighbourStillListed}
        onSymbolChange={setOpen}
        onClose={() => {
          quietFocus.current = true
          if (quietTimer.current !== null) clearTimeout(quietTimer.current)
          quietTimer.current = setTimeout(() => {
            quietFocus.current = false
          }, QUIET_FOCUS_MS)
          setOpen(null)
        }}
      />
    </div>
  )
}
