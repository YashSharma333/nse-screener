import { useEffect, useState } from 'react'
import { useBacktestTrades } from '@/api/hooks'
import type { BacktestTradeWithPartial } from '@/api/types'
import { Button } from '@/components/ui/button'
import { formatDay } from '@/format/dates'
import { formatPlainNumber, formatPrice, formatRupees } from '@/format/money'
import { useIsPhone } from '@/hooks/useMediaQuery'
import { cn } from '@/lib/utils'

const PAGE = 50
const DEFAULT_SORT = 'entry_date'

/** The sortable columns (API trade column names) and the plain ones. */
const COLUMNS = [
  { id: 'symbol', label: 'Symbol', sortable: true, numeric: false },
  { id: 'entry_date', label: 'Entry', sortable: true, numeric: false },
  { id: 'exit_date', label: 'Exit', sortable: true, numeric: false },
  { id: 'shares', label: 'Shares', sortable: false, numeric: true },
  { id: 'entry_price', label: 'Entry price', sortable: false, numeric: true },
  { id: 'exit_price', label: 'Exit price', sortable: false, numeric: true },
  { id: 'exit_reason', label: 'Exit reason', sortable: false, numeric: false },
  { id: 'partial_pnl', label: 'Partial P&L', sortable: false, numeric: true },
  { id: 'remaining_pnl', label: 'Remaining P&L', sortable: false, numeric: true },
  { id: 'costs', label: 'Charges & Taxes', sortable: false, numeric: true },
  { id: 'net_pnl', label: 'Net profit', sortable: true, numeric: true },
  { id: 'r_multiple', label: 'R', sortable: true, numeric: true },
  { id: 'days_held', label: 'Days', sortable: true, numeric: true },
] as const

export interface TradesTableProps {
  runId: string
  /** The series the run traded: the filter offers these. */
  seriesChoices: string[]
  onOpenStock: (symbol: string) => void
  /** Optional trade row callback for charting entry/stop/exit price overlays. */
  onOpenTrade?: (trade: BacktestTradeWithPartial) => void
  /** The shown symbols in row order, for the drawer's arrow keys. */
  onSymbols: (symbols: string[]) => void
  activeSymbol: string | null
}

const day = (iso: string) => formatDay(iso).split(' ').slice(1).join(' ')
const reason = (text: string) => text.replaceAll('_', ' ')
const profitTone = (n: number) =>
  n < 0 ? 'text-red-700 dark:text-red-400' : n > 0 ? 'text-emerald-700 dark:text-emerald-400' : ''

function SymbolButton({
  trade,
  active,
  onOpen,
  onOpenTrade,
}: {
  trade: BacktestTradeWithPartial
  active: boolean
  onOpen: (symbol: string) => void
  onOpenTrade?: (trade: BacktestTradeWithPartial) => void
}) {
  return (
    <>
      <button
        type="button"
        aria-current={active ? 'true' : undefined}
        className={cn(
          'rounded px-1 font-medium underline-offset-2 hover:underline focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none',
          active && 'bg-accent',
        )}
        onClick={() => {
          onOpenTrade?.(trade)
          onOpen(trade.symbol)
        }}
      >
        {trade.symbol}
      </button>
      <span className="ml-1 text-xs text-muted-foreground">{trade.series}</span>
    </>
  )
}

/** The trades of one run, 50 a page: sort on the main columns, filter by series, a stock opens its drawer. */
export function TradesTable({
  runId,
  seriesChoices,
  onOpenStock,
  onOpenTrade,
  onSymbols,
  activeSymbol,
}: TradesTableProps) {
  const [sort, setSort] = useState<string>(DEFAULT_SORT)
  const [descending, setDescending] = useState(false)
  const [offset, setOffset] = useState(0)
  const [series, setSeries] = useState<string | null>(null)
  const phone = useIsPhone()
  const query = useBacktestTrades(runId, { limit: PAGE, offset, sort, descending, series })
  const page = query.data
  const trades = page?.trades

  useEffect(() => {
    onSymbols(trades?.map((t) => t.symbol) ?? [])
  }, [trades, onSymbols])

  function pressSort(id: string) {
    if (id === sort) setDescending(!descending)
    else {
      setSort(id)
      setDescending(false)
    }
    setOffset(0)
  }

  const total = page?.total ?? 0
  return (
    <section aria-label="Trades" className="grid gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="mr-auto text-base font-semibold">Trades</h2>
        <label className="flex items-center gap-2 text-sm">
          Series
          <select
            className="rounded-md border bg-background px-2 py-1"
            value={series ?? ''}
            onChange={(e) => {
              setSeries(e.target.value === '' ? null : e.target.value)
              setOffset(0)
            }}
          >
            <option value="">All series</option>
            {seriesChoices.map((code) => (
              <option key={code} value={code}>
                {code}
              </option>
            ))}
          </select>
        </label>
      </div>
      {query.isError && (
        <div role="alert" className="flex flex-wrap items-center gap-2 text-sm">
          <p>
            {query.error instanceof Error ? query.error.message : 'The trades could not be loaded.'}
          </p>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              void query.refetch()
            }}
          >
            Retry
          </Button>
        </div>
      )}
      {query.isPending && <p className="text-sm text-muted-foreground">Loading trades…</p>}
      {page !== undefined && total === 0 && <p className="text-sm">No trades.</p>}
      {trades !== undefined && trades.length > 0 && !phone && (
        <div className="overflow-x-auto rounded-lg border">
          <table className="w-full text-sm">
            <thead className="bg-muted">
              <tr>
                {COLUMNS.map((c) => (
                  <th
                    key={c.id}
                    scope="col"
                    aria-sort={
                      c.sortable && c.id === sort
                        ? descending
                          ? 'descending'
                          : 'ascending'
                        : undefined
                    }
                    className={cn('px-3 py-2 font-medium', c.numeric ? 'text-right' : 'text-left')}
                  >
                    {c.sortable ? (
                      <button
                        type="button"
                        className="rounded px-1 focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none"
                        onClick={() => {
                          pressSort(c.id)
                        }}
                      >
                        {c.label}
                        <span aria-hidden="true">
                          {c.id === sort ? (descending ? ' ▼' : ' ▲') : ''}
                        </span>
                      </button>
                    ) : (
                      c.label
                    )}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {trades.map((raw) => {
                const t = raw as BacktestTradeWithPartial
                const partialPnl = t.partial_pnl ?? 0
                const remainingPnl = t.remaining_pnl ?? t.net_pnl - t.dividends
                return (
                  <tr key={`${t.symbol}-${t.entry_date}`} className="border-t">
                    <td className="px-3 py-1.5 whitespace-nowrap">
                      <SymbolButton
                        trade={t}
                        active={activeSymbol === t.symbol}
                        onOpen={onOpenStock}
                        onOpenTrade={onOpenTrade}
                      />
                    </td>
                    <td className="px-3 py-1.5 whitespace-nowrap">{day(t.entry_date)}</td>
                    <td className="px-3 py-1.5 whitespace-nowrap">{day(t.exit_date)}</td>
                    <td className="px-3 py-1.5 text-right tabular-nums">{formatRupees(t.shares)}</td>
                    <td className="px-3 py-1.5 text-right tabular-nums">
                      {formatPrice(t.entry_price)}
                    </td>
                    <td className="px-3 py-1.5 text-right tabular-nums">
                      {formatPrice(t.exit_price)}
                    </td>
                    <td className="px-3 py-1.5 whitespace-nowrap">{reason(t.exit_reason)}</td>
                    <td
                      className={cn('px-3 py-1.5 text-right tabular-nums', profitTone(partialPnl))}
                    >
                      {(t.partial_shares ?? 0) > 0 ? formatRupees(partialPnl) : '—'}
                    </td>
                    <td
                      className={cn('px-3 py-1.5 text-right tabular-nums', profitTone(remainingPnl))}
                    >
                      {(t.partial_shares ?? 0) > 0 ? formatRupees(remainingPnl) : '—'}
                    </td>
                    <td className="px-3 py-1.5 text-right tabular-nums">{formatRupees(t.costs)}</td>
                    <td className={cn('px-3 py-1.5 text-right tabular-nums', profitTone(t.net_pnl))}>
                      {formatRupees(t.net_pnl)}
                    </td>
                    <td className="px-3 py-1.5 text-right tabular-nums">
                      {formatPlainNumber(t.r_multiple)}
                    </td>
                    <td className="px-3 py-1.5 text-right tabular-nums">{String(t.days_held)}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
      {trades !== undefined && trades.length > 0 && phone && (
        <div className="grid gap-2">
          {trades.map((t) => (
            <article
              key={`${t.symbol}-${t.entry_date}`}
              className="grid min-w-0 gap-1 rounded-lg border bg-card p-3 text-sm"
            >
              <p>
                <SymbolButton
                  trade={t}
                  active={activeSymbol === t.symbol}
                  onOpen={onOpenStock}
                  onOpenTrade={onOpenTrade}
                />
              </p>
              <p className="text-muted-foreground">{`${day(t.entry_date)} to ${day(t.exit_date)} · ${String(t.days_held)} days · ${reason(t.exit_reason)}`}</p>
              <p>
                <span className={cn('font-medium', profitTone(t.net_pnl))}>
                  {`₹${formatRupees(t.net_pnl)}`}
                </span>
                {` · R ${formatPlainNumber(t.r_multiple)}`}
              </p>
            </article>
          ))}
        </div>
      )}
      {page !== undefined && total > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <p className="mr-auto">{`Showing ${String(offset + 1)} to ${String(Math.min(offset + PAGE, total))} of ${String(total)} trades`}</p>
          <Button
            size="sm"
            variant="outline"
            disabled={offset === 0}
            onClick={() => {
              setOffset(Math.max(0, offset - PAGE))
            }}
          >
            Previous
          </Button>
          <Button
            size="sm"
            variant="outline"
            disabled={offset + PAGE >= total}
            onClick={() => {
              setOffset(offset + PAGE)
            }}
          >
            Next
          </Button>
        </div>
      )}
    </section>
  )
}
