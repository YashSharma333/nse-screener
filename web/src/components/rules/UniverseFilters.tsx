import { useId } from 'react'
import { Input } from '@/components/ui/input'
import { formatRupees } from '@/format/money'
import { cn } from '@/lib/utils'

export interface SeriesChip {
  series: string
  /** Undefined before a run (no counts yet). */
  matches?: number
  scanned?: number
}

export interface UniverseFiltersProps {
  chips: SeriesChip[]
  selected: string[]
  onToggleSeries: (series: string) => void
  /** Text in the market-cap box (kept by the page so a bad entry can stay visible). */
  minCapText: string
  onMinCapChange: (text: string) => void
  /** Message under the box, e.g. "Enter a number". */
  minCapError?: string | null
}

/** Series chips and minimum market cap. These only filter the rows already received; they never run a scan. */
export function UniverseFilters({
  chips,
  selected,
  onToggleSeries,
  minCapText,
  onMinCapChange,
  minCapError = null,
}: UniverseFiltersProps) {
  const capId = useId()
  const errId = useId()
  return (
    <div className="flex flex-col gap-3 sm:flex-row sm:flex-wrap sm:items-end">
      <div role="group" aria-label="Series" className="flex flex-wrap gap-2">
        {chips.map((c) => {
          const on = selected.includes(c.series)
          const text =
            c.matches === undefined || c.scanned === undefined
              ? c.series
              : `${c.series} ${formatRupees(c.matches)} / ${formatRupees(c.scanned)}`
          return (
            <button
              key={c.series}
              type="button"
              aria-pressed={on}
              onClick={() => {
                onToggleSeries(c.series)
              }}
              className={cn(
                'rounded-full border px-3 py-1 text-sm tabular-nums outline-none focus-visible:ring-3 focus-visible:ring-ring/50',
                on
                  ? 'border-primary bg-primary text-primary-foreground'
                  : 'bg-background hover:bg-accent',
              )}
            >
              {text}
            </button>
          )
        })}
      </div>
      <div className="grid gap-1">
        <label htmlFor={capId} className="text-sm">
          Min market cap (₹ cr)
        </label>
        <Input
          id={capId}
          inputMode="decimal"
          className="w-full sm:w-40"
          value={minCapText}
          aria-invalid={minCapError !== null}
          aria-describedby={minCapError === null ? undefined : errId}
          onChange={(e) => {
            onMinCapChange(e.target.value)
          }}
        />
        {minCapError !== null && (
          <p id={errId} className="text-sm text-red-700 dark:text-red-400">
            {minCapError}
          </p>
        )}
      </div>
    </div>
  )
}
