import { useId } from 'react'
import { Input } from '@/components/ui/input'

export interface UniverseFiltersProps {
  /** Text in the market-cap box (kept by the page so a bad entry can stay visible). */
  minCapText: string
  onMinCapChange: (text: string) => void
  /** Message under the box, e.g. "Enter a number". */
  minCapError?: string | null
}

/**
 * Minimum market cap filter (series selection moved into the root group header in Phase 5B).
 * Filters rows already received; never triggers a new scan.
 */
export function UniverseFilters({
  minCapText,
  onMinCapChange,
  minCapError = null,
}: UniverseFiltersProps) {
  const capId = useId()
  const errId = useId()
  return (
    <div className="flex flex-wrap items-end gap-3">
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
