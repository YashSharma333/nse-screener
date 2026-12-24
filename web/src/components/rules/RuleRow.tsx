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
  /** Messages from the live check for this rule: it gets an outline and the messages under it. */
  problems?: readonly string[]
  /** The rule's note, shown under it as text. */
  note?: string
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
  problems,
  note,
}: RuleRowProps) {
  return (
    <div
      className={cn(
        'flex flex-wrap items-center gap-x-3 gap-y-1 py-1',
        problems !== undefined &&
          problems.length > 0 &&
          'rounded-md outline outline-2 outline-red-500',
      )}
      data-invalid={problems !== undefined && problems.length > 0 ? 'true' : undefined}
    >
      <Switch
        size="sm"
        checked={checked}
        onCheckedChange={onCheckedChange}
        aria-label={switchName}
      />
      {words !== undefined && (
        <span className={cn('min-w-0 max-w-full', !effectivelyOn && 'opacity-60')}>{words}</span>
      )}
      {words !== undefined && actions !== undefined && (
        <span className="ml-auto inline-flex shrink-0 items-center gap-0.5">{actions}</span>
      )}
      <span
        className={cn(
          'min-w-0 break-words text-sm',
          words !== undefined && 'basis-full pl-9 text-xs text-muted-foreground',
          !effectivelyOn && 'text-muted-foreground line-through opacity-60',
        )}
      >
        {text}
      </span>
      {!effectivelyOn && <span className="text-sm text-muted-foreground">(off)</span>}
      {badge}
      {words === undefined && actions}
      {problems?.map((message, i) => (
        <p
          key={`${String(i)} ${message}`}
          role="alert"
          className="basis-full pl-9 text-sm text-red-700 dark:text-red-300"
        >
          Problem: {message}
        </p>
      ))}
      {note !== undefined && note !== '' && (
        <p className="basis-full pl-9 text-xs italic text-muted-foreground">Note: {note}</p>
      )}
    </div>
  )
}
