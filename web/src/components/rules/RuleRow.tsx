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
  /** Clickable words (RuleLine) shown instead of the plain text; the text then sits under them. */
  words?: ReactNode
  /** Extra buttons at the end of the row (copy). */
  actions?: ReactNode
}

/** One rule: switch, plain-English text and pass badge. Off is shown by dimming, strike-through and "(off)". */
export function RuleRow({
  switchName,
  text,
  checked,
  effectivelyOn,
  onCheckedChange,
  badge,
  words,
  actions,
}: RuleRowProps) {
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 py-1">
      <Switch
        size="sm"
        checked={checked}
        onCheckedChange={onCheckedChange}
        aria-label={switchName}
      />
      {words !== undefined && <span className={cn(!effectivelyOn && 'opacity-60')}>{words}</span>}
      <span
        className={cn(
          'text-sm',
          words !== undefined && 'basis-full pl-9 text-xs text-muted-foreground',
          !effectivelyOn && 'text-muted-foreground line-through opacity-60',
        )}
      >
        {text}
      </span>
      {!effectivelyOn && <span className="text-sm text-muted-foreground">(off)</span>}
      {badge}
      {actions}
    </div>
  )
}
