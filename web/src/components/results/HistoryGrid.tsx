import type { HistoryResponse } from '@/api/types'
import { formatDay, formatDayShort } from '@/format/dates'
import { formatRupees } from '@/format/money'
import { cn } from '@/lib/utils'

export interface HistoryGridProps {
  data: HistoryResponse
  onOpen: (symbol: string) => void
  /** The stock whose drawer is open, marked in the grid. */
  activeSymbol?: string | null
}

/**
 * A stock-by-day grid: a row per stock, a column per trading day (oldest left), a mark where the
 * stock matched. The day counts are the true counts even when the stock rows were cut. It scrolls
 * sideways inside its own box and keeps the symbol column in view.
 */
export function HistoryGrid({ data, onOpen, activeSymbol = null }: HistoryGridProps) {
  const { days, counts, rows } = data
  return (
    <div className="grid gap-2">
      {data.truncated && (
        <p className="text-sm">
          {`Showing ${formatRupees(rows.length)} of ${formatRupees(data.total_stocks)} stocks (most days first).`}
        </p>
      )}
      {rows.length === 0 && <p className="text-sm">No stock matched on these days.</p>}
      <div className="overflow-x-auto rounded-lg border">
        <table className="w-full border-collapse text-sm">
          <thead className="bg-muted">
            <tr>
              <th
                scope="col"
                className="sticky left-0 z-10 bg-muted px-3 py-2 text-left font-medium"
              >
                Stock
              </th>
              {days.map((day, i) => (
                <th
                  key={day}
                  scope="col"
                  className="px-2 py-2 text-center font-medium whitespace-nowrap"
                >
                  <span className="block">{formatDayShort(day)}</span>
                  <span className="block text-xs font-normal text-muted-foreground">
                    {formatRupees(counts[i] ?? 0)}
                  </span>
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row) => {
              const hit = new Set(row.days_hit)
              return (
                <tr key={`${row.symbol}-${row.series}`} className="border-t">
                  <th
                    scope="row"
                    className="sticky left-0 z-10 bg-background px-3 py-1.5 text-left font-medium whitespace-nowrap"
                  >
                    <button
                      type="button"
                      aria-current={activeSymbol === row.symbol ? 'true' : undefined}
                      className={cn(
                        'rounded px-1 underline-offset-2 hover:underline focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none',
                        activeSymbol === row.symbol && 'bg-accent',
                      )}
                      onClick={() => {
                        onOpen(row.symbol)
                      }}
                    >
                      {row.symbol}
                    </button>
                    <span className="ml-2 text-xs font-normal text-muted-foreground">
                      {row.series}
                    </span>
                  </th>
                  {days.map((day, i) => (
                    <td key={day} className="px-2 py-1.5 text-center">
                      {hit.has(i) && (
                        <>
                          <span
                            aria-hidden="true"
                            className="text-emerald-600 dark:text-emerald-400"
                          >
                            ●
                          </span>
                          <span className="sr-only">{`${row.symbol} matched on ${formatDay(day)}`}</span>
                        </>
                      )}
                    </td>
                  ))}
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}
