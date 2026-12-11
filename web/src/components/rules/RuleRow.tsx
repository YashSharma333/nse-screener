import type { ReactNode } from 'react'
import { Switch } from '@/components/ui/switch'
import { cn } from '@/lib/utils'

export interface RuleRowProps {
  /** Path as shown in the switch name: "Rule 1.0 on". */
  switchName: string
  text: string
  /** The part's own switch. */
  checked: boolean
  /** On after counting switched-off groups above it; off-by-ancestor rows look off but keep their own switch. */
  effectivelyOn: boolean
  onCheckedChange: (checked: boolean) => void
  badge?: ReactNode
}

/** One rule: switch, plain-English text and pass badge. Off is shown by dimming, strike-through and "(off)". */
export function RuleRow({
  switchName,
  text,
  checked,
  effectivelyOn,
  onCheckedChange,
  badge,
}: RuleRowProps) {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 py-1">
      <Switch
        size="sm"
        checked={checked}
        onCheckedChange={onCheckedChange}
        aria-label={switchName}
      />
      <span
        className={cn('text-sm', !effectivelyOn && 'text-muted-foreground line-through opacity-60')}
      >
        {text}
      </span>
      {!effectivelyOn && <span className="text-sm text-muted-foreground">(off)</span>}
      {badge}
    </div>
  )
}
