import { useHealth } from '@/api/hooks'
import { formatDay } from '@/format/dates'
import { cn } from '@/lib/utils'

export function DataBadge() {
  const { data, isError } = useHealth()
  if (!data && isError)
    return (
      <span
        data-testid="data-badge"
        className="text-sm font-medium text-amber-700 dark:text-amber-400"
      >
        Data status unavailable
      </span>
    )
  if (!data)
    return (
      <span data-testid="data-badge" className="text-sm text-muted-foreground">
        Checking data…
      </span>
    )

  if (data.data_date === null) {
    return (
      <span data-testid="data-badge" className="text-sm font-medium text-red-700 dark:text-red-400">
        <span aria-hidden="true">● </span>No data yet
      </span>
    )
  }
  const state = data.stale ? 'stale' : 'fresh'
  return (
    <span
      data-testid="data-badge"
      className={cn(
        'text-sm',
        data.stale ? 'font-medium text-amber-700 dark:text-amber-400' : 'text-muted-foreground',
      )}
    >
      Data as of {formatDay(data.data_date)} <span aria-hidden="true">●</span> {state}
    </span>
  )
}
