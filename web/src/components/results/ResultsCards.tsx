import { useEffect, useRef, useState } from 'react'
import type { ScanRow } from '@/api/types'
import { formatCrore, formatPrice } from '@/format/money'
import { formatChange } from '@/format/percent'
import { cn } from '@/lib/utils'
import type { SortState } from './ResultsTable'

/** Cards drawn before "Show more"; keeps a 3,000-row result cheap on a phone. */
export const CARD_PAGE = 100

const SORT_OPTIONS = [
  { id: 'symbol', label: 'Symbol' },
  { id: 'close', label: 'Close' },
  { id: 'change_1d', label: '% Change' },
  { id: 'market_cap', label: 'Market cap' },
] as const

const OTHER = '__other'

const TONE_CLASS = {
  up: 'text-emerald-700 dark:text-emerald-400',
  down: 'text-red-700 dark:text-red-400',
  flat: 'text-muted-foreground',
  none: 'text-muted-foreground',
} as const

interface Props {
  /** Already filtered and sorted: the very rows the table would show. */
  rows: ScanRow[]
  sort: SortState | null
  onSortChange: (next: SortState | null) => void
  onOpenStock: (symbol: string) => void
  activeSymbol?: string | null
}

const FOCUS = 'focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none'

export function ResultsCards({
  rows,
  sort,
  onSortChange,
  onOpenStock,
  activeSymbol = null,
}: Props) {
  const [limit, setLimit] = useState(CARD_PAGE)
  // A new row list (search, series, market cap, sort or a new run) starts again at the first page.
  const [seenRows, setSeenRows] = useState(rows)
  if (seenRows !== rows) {
    setSeenRows(rows)
    setLimit(CARD_PAGE)
  }
  const box = useRef<HTMLDivElement>(null)
  // Bring the open card into view when the drawer steps to another symbol (not on a re-sort).
  const scrolledFor = useRef<string | null>(null)
  useEffect(() => {
    if (activeSymbol === null) {
      scrolledFor.current = null
      return
    }
    if (scrolledFor.current === activeSymbol) return
    const el = Array.from(box.current?.querySelectorAll<HTMLElement>('[data-symbol]') ?? []).find(
      (e) => e.dataset.symbol === activeSymbol,
    )
    if (el === undefined) return
    scrolledFor.current = activeSymbol
    if (typeof el.scrollIntoView === 'function') el.scrollIntoView({ block: 'nearest' })
  }, [activeSymbol, rows])
  // The drawer's symbol is always drawn, so stepping past the first page keeps its card mounted.
  const activeIndex = activeSymbol === null ? -1 : rows.findIndex((r) => r.symbol === activeSymbol)
  // Raise the limit itself (derived state, runs once: afterwards the guard is false), so the card
  // the drawer stepped to is still drawn after the drawer closes and focus can return to it.
  if (activeIndex + 1 > limit) setLimit(activeIndex + 1)
  const count = Math.min(rows.length, Math.max(limit, activeIndex + 1))
  const known = SORT_OPTIONS.some((o) => o.id === sort?.id)

  return (
    <div ref={box} className="grid gap-3 max-sm:pb-16">
      <div className="flex items-center gap-2">
        <label htmlFor="cards-sort" className="text-sm font-medium">
          Sort by
        </label>
        <select
          id="cards-sort"
          className={cn('h-11 min-w-0 flex-1 rounded-md border bg-background px-2 text-sm', FOCUS)}
          value={sort === null ? '' : known ? sort.id : OTHER}
          onChange={(e) => {
            const id = e.target.value
            // First choice of a column: names A to Z, numbers biggest first.
            onSortChange(id === '' ? null : { id, desc: id !== 'symbol' })
          }}
        >
          <option value="">Default order</option>
          {sort !== null && !known && (
            <option value={OTHER} disabled>
              Another column
            </option>
          )}
          {SORT_OPTIONS.map((o) => (
            <option key={o.id} value={o.id}>
              {o.label}
            </option>
          ))}
        </select>
        <button
          type="button"
          disabled={sort === null}
          aria-label={
            sort === null
              ? 'Sort direction (pick a column first)'
              : sort.desc
                ? 'Descending, switch to ascending'
                : 'Ascending, switch to descending'
          }
          className={cn('h-11 min-w-11 rounded-md border px-3 text-sm disabled:opacity-50', FOCUS)}
          onClick={() => {
            if (sort !== null) onSortChange({ id: sort.id, desc: !sort.desc })
          }}
        >
          {sort?.desc ? '▼ Desc' : '▲ Asc'}
        </button>
      </div>
      <ul className="grid gap-2">
        {rows.slice(0, count).map((r) => {
          const { text, tone } = formatChange(r.change_1d)
          const price = formatPrice(r.close)
          return (
            <li key={r.symbol}>
              <button
                type="button"
                aria-label={`${r.symbol}, close ${price}, ${text}`}
                data-symbol={r.symbol}
                className={cn(
                  'grid min-h-11 w-full grid-cols-[1fr_auto] gap-x-3 rounded-lg border px-3 py-2 text-left text-sm hover:bg-muted/50',
                  FOCUS,
                  activeSymbol === r.symbol && 'bg-muted',
                )}
                onClick={() => {
                  onOpenStock(r.symbol)
                }}
              >
                <span className="font-medium">
                  {r.symbol} <span className="font-normal text-muted-foreground">{r.series}</span>
                </span>
                <span className="text-right tabular-nums">{price}</span>
                <span className="text-muted-foreground tabular-nums">
                  {formatCrore(r.market_cap_crore)}
                </span>
                <span className={cn('text-right tabular-nums', TONE_CLASS[tone])}>{text}</span>
              </button>
            </li>
          )
        })}
      </ul>
      {count < rows.length && (
        <button
          type="button"
          className={cn('h-11 rounded-md border text-sm', FOCUS)}
          onClick={() => {
            setLimit(count + CARD_PAGE)
          }}
        >
          {`Show more (${String(rows.length - count)} left)`}
        </button>
      )}
    </div>
  )
}
