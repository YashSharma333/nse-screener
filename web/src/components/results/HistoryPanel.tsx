import { useEffect, useState } from 'react'
import { useHistory } from '@/api/useHistory'
import { MAX_ATTEMPTS } from '@/api/useScan'
import { Button } from '@/components/ui/button'
import { formatDay } from '@/format/dates'
import { formatRupees } from '@/format/money'
import { cn } from '@/lib/utils'
import type { Node } from '@/model/tree'
import { HistoryGrid } from './HistoryGrid'

/** The day counts the page offers; the API allows more (`API_HISTORY_GRID_DAYS_MAX`). */
const DAY_CHOICES = [10, 20, 60] as const
const DEFAULT_DAYS = 20

export interface HistoryPanelProps {
  /** The rules being edited (the grid is for these, saved or not). */
  condition: Node
  /** The selected series codes, sent with the request. */
  series: string[]
  /** Why the history cannot run now (disables the button and is shown). */
  disabledReason?: string
  /** True when the minimum market cap box has a value (the grid does not apply it). */
  minCapSet: boolean
  onOpenStock: (symbol: string) => void
  /** The grid's symbols, in row order, for the drawer's arrow keys. */
  onSymbols: (symbols: string[]) => void
  activeSymbol: string | null
}

/** The History view of the scanner page: day choice, a button that runs it, the grid. */
export function HistoryPanel({
  condition,
  series,
  disabledReason,
  minCapSet,
  onOpenStock,
  onSymbols,
  activeSymbol,
}: HistoryPanelProps) {
  const [days, setDays] = useState<number>(DEFAULT_DAYS)
  const history = useHistory()
  const { state } = history
  const active = state.phase === 'running' || state.phase === 'waiting'
  const result = state.result

  useEffect(() => {
    onSymbols(result?.rows.map((r) => r.symbol) ?? [])
  }, [result, onSymbols])

  const show = () => {
    history.run(condition, days, series)
  }

  return (
    <section aria-label="History" className="grid gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <div role="group" aria-label="Days" className="flex gap-1">
          {DAY_CHOICES.map((n) => (
            <Button
              key={n}
              type="button"
              size="sm"
              variant={days === n ? 'default' : 'outline'}
              aria-pressed={days === n}
              onClick={() => {
                setDays(n)
              }}
            >
              {`${String(n)} days`}
            </Button>
          ))}
        </div>
        <Button
          type="button"
          onClick={show}
          disabled={active || disabledReason !== undefined}
          aria-disabled={active || disabledReason !== undefined}
        >
          Show history
        </Button>
        {active && (
          <Button type="button" variant="outline" onClick={history.cancel}>
            Cancel
          </Button>
        )}
        <p role="status" className={cn('text-sm', !active && 'sr-only')}>
          {state.phase === 'running' && `Running… ${String(state.elapsedSeconds)} s`}
          {state.phase === 'waiting' &&
            `Another scan is running, trying again… (attempt ${String(state.attempt)} of ${String(MAX_ATTEMPTS)})`}
        </p>
      </div>
      {disabledReason !== undefined && <p className="text-sm">{disabledReason}</p>}
      {minCapSet && (
        <p className="text-sm text-muted-foreground">
          The minimum market cap box is not applied to the history.
        </p>
      )}
      {state.phase === 'error' && state.error && (
        <div
          role="alert"
          className="flex flex-wrap items-center gap-2 rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-900 dark:border-red-800 dark:bg-red-950 dark:text-red-200"
        >
          <p>{state.error.detail}</p>
          <Button size="sm" variant="outline" onClick={show}>
            Retry
          </Button>
        </div>
      )}
      {result && (
        <>
          <p className="text-sm font-medium">
            {`${formatRupees(result.total_stocks)} ${result.total_stocks === 1 ? 'stock' : 'stocks'} matched on at least one of the last ${String(result.days.length)} days · ${formatRupees(result.stocks_scanned)} stocks scanned · ${result.seconds.toFixed(1)} s · ${formatDay(result.data_date)}`}
          </p>
          <HistoryGrid data={result} onOpen={onOpenStock} activeSymbol={activeSymbol} />
        </>
      )}
    </section>
  )
}
