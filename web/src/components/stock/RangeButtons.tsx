import { Button } from '@/components/ui/button'
import { HISTORY_DAYS_MAX } from '@/api/useStock'

export const RANGES = [
  { label: '1M', days: 21 },
  { label: '3M', days: 63 },
  { label: '6M', days: 126 },
  { label: '1Y', days: 250 },
  { label: 'All', days: HISTORY_DAYS_MAX },
] as const

/** Chart range choice; the pressed state, not only the colour, says which one is on. */
export function RangeButtons({
  days,
  onChange,
}: {
  days: number
  onChange: (days: number) => void
}) {
  return (
    <div role="group" aria-label="Chart range" className="flex gap-1">
      {RANGES.map((r) => (
        <Button
          key={r.label}
          type="button"
          size="sm"
          variant={days === r.days ? 'default' : 'outline'}
          aria-pressed={days === r.days}
          onClick={() => {
            onChange(r.days)
          }}
        >
          {r.label}
        </Button>
      ))}
    </div>
  )
}
