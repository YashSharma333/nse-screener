import {
  useCallback,
  useDeferredValue,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react'
import { createColumnHelper, tableFeatures, useTable } from '@tanstack/react-table'
import { useVirtualizer } from '@tanstack/react-virtual'
import type { ScanRow } from '@/api/types'
import { formatChange } from '@/format/percent'
import { formatCrore } from '@/format/money'
import { cn } from '@/lib/utils'
import { useIsPhone } from '@/hooks/useMediaQuery'
import { CHART_WIDTH, HoverChart } from './HoverChart'
import { ResultsCards } from './ResultsCards'

export interface SortState {
  id: string
  desc: boolean
}

export interface ResultsTableProps {
  /** Already filtered by the caller (series and market cap). */
  rows: ScanRow[]
  /** The value columns the user chose to show. */
  valueColumns: string[]
  sort: SortState | null
  onSortChange: (next: SortState | null) => void
  onOpenStock: (symbol: string) => void
  /** Symbol search; applied here, deferred, so typing stays smooth. */
  search: string
  /** Content of the hover popover for a symbol; default is the 63-day chart. */
  hoverSlot?: (symbol: string) => ReactNode
  /** The symbol open in the stock drawer: its row is scrolled into view when it changes (that also keeps it mounted), and focus returned to a row after the drawer closes does not open its hover chart. */
  activeSymbol?: string | null
}

/** Column ids: symbol, series, close, change_1d, market_cap; value columns are `v:<name>`. */
const ROW_HEIGHT = 40
const OVERSCAN = 6
const HOVER_DELAY_MS = 300
/** After the drawer closes, a row focus within this time is the focus coming back, not a hover request. */
const QUIET_FOCUS_MS = 1000
/** Chart width plus the popover's padding and border; used to keep it inside the viewport. */
const POPOVER_WIDTH = CHART_WIDTH + 20
const POPOVER_MARGIN = 10
/** jsdom has no layout; the virtualizer renders this window until it can measure the element. */
const INITIAL_RECT = { width: 800, height: 400 }

type Cell = number | string | null

function cellOf(row: ScanRow, id: string): Cell {
  switch (id) {
    case 'symbol':
      return row.symbol
    case 'series':
      return row.series
    case 'close':
      return row.close
    case 'change_1d':
      return row.change_1d
    case 'market_cap':
      return row.market_cap_crore
    default:
      return id.startsWith('v:') ? (row.values[id.slice(2)] ?? null) : null
  }
}

/** Stable sort, missing numbers always last (also when descending). */
export function sortRows(rows: ScanRow[], sort: SortState | null): ScanRow[] {
  if (sort === null) return rows
  const dir = sort.desc ? -1 : 1
  return [...rows].sort((a, b) => {
    const x = cellOf(a, sort.id)
    const y = cellOf(b, sort.id)
    if (x === null && y === null) return 0
    if (x === null) return 1
    if (y === null) return -1
    if (x === y) return 0
    return (x < y ? -1 : 1) * dir
  })
}

function formatPlain(n: number | null): string {
  if (n === null || !Number.isFinite(n)) return '—'
  return n.toLocaleString('en-IN', { maximumFractionDigits: 2 })
}

const TONE_CLASS = {
  up: 'text-emerald-700 dark:text-emerald-400',
  down: 'text-red-700 dark:text-red-400',
  flat: 'text-muted-foreground',
  none: 'text-muted-foreground',
} as const

// Core only: the rows arrive sorted and filtered, the table lays out columns and cells.
const features = tableFeatures({})
const helper = createColumnHelper<typeof features, ScanRow>()
const NUMERIC = new Set(['close', 'change_1d', 'market_cap'])

function ariaSort(sort: SortState | null, id: string): 'ascending' | 'descending' | 'none' {
  if (sort === null || sort.id !== id) return 'none'
  return sort.desc ? 'descending' : 'ascending'
}

function nextSort(sort: SortState | null, id: string): SortState | null {
  if (sort === null || sort.id !== id) return { id, desc: false }
  return sort.desc ? null : { id, desc: true }
}

interface Hover {
  symbol: string
  x: number
  y: number
}

export function ResultsTable({
  rows,
  valueColumns,
  sort,
  onSortChange,
  onOpenStock,
  search,
  hoverSlot = (symbol) => <HoverChart symbol={symbol} />,
  activeSymbol = null,
}: ResultsTableProps) {
  // Sorted on (rows, sort) only; the search then filters the sorted array.
  const sorted = useMemo(() => sortRows(rows, sort), [rows, sort])
  const deferredSearch = useDeferredValue(search)
  const phone = useIsPhone()
  const visible = useMemo(() => {
    const q = deferredSearch.trim().toLowerCase()
    return q === '' ? sorted : sorted.filter((r) => r.symbol.toLowerCase().includes(q))
  }, [sorted, deferredSearch])

  const [hover, setHover] = useState<Hover | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null)
  const hoverEl = useRef<HTMLElement | null>(null)
  const tipId = useId()

  const cancelTimer = useCallback(() => {
    if (timer.current !== null) clearTimeout(timer.current)
    timer.current = null
  }, [])
  const startHover = useCallback(
    (symbol: string, el: HTMLElement) => {
      cancelTimer()
      timer.current = setTimeout(() => {
        const box = el.getBoundingClientRect()
        const x = Math.max(
          POPOVER_MARGIN,
          Math.min(box.left, window.innerWidth - POPOVER_WIDTH - POPOVER_MARGIN),
        )
        hoverEl.current = el
        setHover({ symbol, x, y: box.bottom + 4 })
      }, HOVER_DELAY_MS)
    },
    [cancelTimer],
  )
  const endHover = useCallback(() => {
    cancelTimer()
    setHover(null)
  }, [cancelTimer])
  // Never leave a timer running after unmount.
  useEffect(() => cancelTimer, [cancelTimer])
  const scrollRef = useRef<HTMLDivElement>(null)
  // While the popover is open: Escape anywhere or a scroll of the table closes it, and the
  // symbol button points at it for screen readers.
  const open = hover !== null
  useEffect(() => {
    if (!open) return
    const el = hoverEl.current
    el?.setAttribute('aria-describedby', tipId)
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') endHover()
    }
    const scroller = scrollRef.current
    document.addEventListener('keydown', onKey)
    scroller?.addEventListener('scroll', endHover)
    return () => {
      el?.removeAttribute('aria-describedby')
      document.removeEventListener('keydown', onKey)
      scroller?.removeEventListener('scroll', endHover)
    }
  }, [open, tipId, endHover])

  // Focus that comes back to a row when the drawer closes is not a request for its chart.
  const quietFocus = useRef(false)
  const previousActive = useRef(activeSymbol)
  useEffect(() => {
    if (previousActive.current !== null && activeSymbol === null) {
      quietFocus.current = true
      const timer = setTimeout(() => {
        quietFocus.current = false
      }, QUIET_FOCUS_MS)
      previousActive.current = activeSymbol
      return () => {
        clearTimeout(timer)
      }
    }
    previousActive.current = activeSymbol
  }, [activeSymbol])

  const columns = useMemo(() => {
    const value = valueColumns.map((id) =>
      helper.accessor((r) => r.values[id] ?? null, {
        id: `v:${id}`,
        header: id,
        cell: (c) => formatPlain(c.getValue()),
      }),
    )
    return helper.columns([
      helper.accessor('symbol', {
        id: 'symbol',
        header: 'Symbol',
        cell: (c) => (
          <button
            type="button"
            tabIndex={0}
            data-symbol={c.getValue()}
            className="rounded font-medium underline-offset-2 hover:underline focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
            onMouseEnter={(e) => {
              startHover(c.getValue(), e.currentTarget)
            }}
            onMouseLeave={endHover}
            onFocus={(e) => {
              if (!quietFocus.current) startHover(c.getValue(), e.currentTarget)
            }}
            onBlur={endHover}
            onKeyDown={(e) => {
              if (e.key === 'Escape') endHover()
            }}
          >
            {c.getValue()}
          </button>
        ),
      }),
      helper.accessor('series', { id: 'series', header: 'Series' }),
      helper.accessor('close', {
        id: 'close',
        header: 'Close',
        cell: (c) => formatPlain(c.getValue()),
      }),
      helper.accessor('change_1d', {
        id: 'change_1d',
        header: '% Change',
        cell: (c) => {
          const { text, tone } = formatChange(c.getValue())
          return <span className={TONE_CLASS[tone]}>{text}</span>
        },
      }),
      helper.accessor('market_cap_crore', {
        id: 'market_cap',
        header: 'Market cap',
        cell: (c) => formatCrore(c.getValue()),
      }),
      ...value,
    ])
  }, [valueColumns, startHover, endHover])

  // Rows are already sorted here, so the table only lays out columns.
  const table = useTable({ features, columns, data: visible })
  const tableRows = table.getRowModel().rows

  // TanStack Virtual returns unmemoisable functions; the compiler rule only skips this component.
  // eslint-disable-next-line react-hooks/incompatible-library
  const virtualizer = useVirtualizer({
    count: tableRows.length,
    getScrollElement: () => scrollRef.current,
    estimateSize: () => ROW_HEIGHT,
    overscan: OVERSCAN,
    initialRect: INITIAL_RECT,
  })
  // Bring the drawer's row into view when the open symbol changes (not on a re-sort or a new
  // filter: the user may have scrolled). Rows have a fixed height, so the position is arithmetic.
  const scrolledFor = useRef<string | null>(null)
  useEffect(() => {
    const el = scrollRef.current
    if (activeSymbol === null) {
      scrolledFor.current = null
      return
    }
    if (el === null || scrolledFor.current === activeSymbol) return
    const index = visible.findIndex((r) => r.symbol === activeSymbol)
    if (index < 0) return
    scrolledFor.current = activeSymbol
    const top = index * ROW_HEIGHT
    // The sticky header covers the first ROW_HEIGHT pixels of the viewport.
    if (top < el.scrollTop) el.scrollTop = top
    else if (top + 2 * ROW_HEIGHT > el.scrollTop + el.clientHeight) {
      el.scrollTop = top + 2 * ROW_HEIGHT - el.clientHeight
    }
  }, [activeSymbol, visible])
  const items = virtualizer.getVirtualItems()
  const first = items[0]
  const last = items[items.length - 1]
  const padTop = first?.start ?? 0
  const padBottom = last === undefined ? 0 : virtualizer.getTotalSize() - last.end
  const colCount = columns.length

  if (visible.length === 0 && deferredSearch.trim() !== '') {
    return <p className="text-sm">{`No symbol matches "${deferredSearch.trim()}".`}</p>
  }
  if (phone) {
    return (
      <ResultsCards
        rows={visible}
        sort={sort}
        onSortChange={onSortChange}
        onOpenStock={onOpenStock}
        activeSymbol={activeSymbol}
      />
    )
  }
  return (
    <div className="relative">
      <div ref={scrollRef} className="max-h-[32rem] overflow-auto rounded-lg border">
        <table role="table" className="w-full text-sm" aria-rowcount={tableRows.length + 1}>
          <thead className="sticky top-0 z-10 bg-muted">
            {table.getHeaderGroups().map((group) => (
              <tr key={group.id} aria-rowindex={1}>
                {group.headers.map((header) => {
                  const id = header.column.id
                  const numeric = NUMERIC.has(id) || id.startsWith('v:')
                  const state = ariaSort(sort, id)
                  return (
                    <th
                      key={header.id}
                      scope="col"
                      aria-sort={state}
                      className={cn('px-3 py-2 font-medium', numeric ? 'text-right' : 'text-left')}
                    >
                      <button
                        type="button"
                        className="rounded px-1 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
                        onClick={() => {
                          onSortChange(nextSort(sort, id))
                        }}
                      >
                        <table.FlexRender header={header} />
                        <span aria-hidden="true">
                          {state === 'ascending' ? ' ▲' : state === 'descending' ? ' ▼' : ''}
                        </span>
                      </button>
                    </th>
                  )
                })}
              </tr>
            ))}
          </thead>
          <tbody>
            {padTop > 0 && (
              <tr aria-hidden="true" style={{ height: padTop }}>
                <td colSpan={colCount} />
              </tr>
            )}
            {items.map((item) => {
              const row = tableRows[item.index]
              if (row === undefined) return null
              const symbol = row.original.symbol
              return (
                // The symbol button inside is the keyboard path; the click here is the pointer path.
                <tr
                  key={row.id}
                  aria-rowindex={item.index + 2}
                  style={{ height: ROW_HEIGHT }}
                  className="cursor-pointer border-t hover:bg-muted/50"
                  onClick={() => {
                    onOpenStock(symbol)
                  }}
                >
                  {row.getAllCells().map((cell) => {
                    const numeric = NUMERIC.has(cell.column.id) || cell.column.id.startsWith('v:')
                    return (
                      <td
                        key={cell.id}
                        className={cn('px-3', numeric ? 'text-right tabular-nums' : 'text-left')}
                      >
                        <table.FlexRender cell={cell} />
                      </td>
                    )
                  })}
                </tr>
              )
            })}
            {padBottom > 0 && (
              <tr aria-hidden="true" style={{ height: padBottom }}>
                <td colSpan={colCount} />
              </tr>
            )}
          </tbody>
        </table>
      </div>
      {hover !== null && (
        <div
          id={tipId}
          role="tooltip"
          className="fixed z-50 rounded-lg border bg-popover p-2 shadow-md"
          style={{ left: hover.x, top: hover.y }}
        >
          {hoverSlot(hover.symbol)}
        </div>
      )}
    </div>
  )
}
