import { formatRupees } from '@/format/money'
import { cn } from '@/lib/utils'

export interface PassBadgeProps {
  /** `part_counts[path]` of the last run: stocks passing per series; undefined hides the badge. */
  counts: Record<string, number> | undefined
  /** The series the user has selected. */
  series: string[]
  /** True when the tree was edited after the run that produced these counts. */
  outdated?: boolean
}

/** How many stocks of the selected series pass one rule or group, with a warning when a series has none. */
export function PassBadge({ counts, series, outdated = false }: PassBadgeProps) {
  if (counts === undefined) return null
  const per = series.map((s) => ({ series: s, count: counts[s] ?? 0 }))
  const total = per.reduce((sum, p) => sum + p.count, 0)
  const warn = per.some((p) => p.count === 0)
  return (
    <span
      className={cn('inline-flex flex-wrap items-center gap-1 text-xs', outdated && 'opacity-50')}
      title={outdated ? '(before your last change)' : undefined}
    >
      <span className="font-medium tabular-nums">{`${formatRupees(total)} pass`}</span>
      {warn && (
        <span className="rounded-full bg-amber-100 px-2 py-0.5 text-amber-900 dark:bg-amber-950 dark:text-amber-200">
          {per.map((p) => `${p.series} ${formatRupees(p.count)}`).join(' · ')}
        </span>
      )}
      {outdated && <span className="text-muted-foreground">(before your last change)</span>}
    </span>
  )
}
