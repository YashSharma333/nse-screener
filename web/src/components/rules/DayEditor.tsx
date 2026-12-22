import { useId, useState } from 'react'
import { WordButton } from './WordButton'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { daysAgoText, setDaysAgo } from '@/model/catalog'
import type { FieldNode, IndexNode, IndicatorNode, WindowNode } from '@/model/tree'
import { cn } from '@/lib/utils'

export type DayNode = FieldNode | IndexNode | IndicatorNode | WindowNode

export interface DayEditorProps<T extends DayNode> {
  node: T
  onChange: (node: T) => void
  /** "Left" or "Right", for the accessible name "Left days ago". */
  side: string
  /** Optional action to switch every day offset inside the current rule to Daily. */
  onSwitchAll?: () => void
}

const PRESET_DAYS = [0, 1, 2, 3, 20, 60, 120, 180, 252] as const

function presetLabel(days: number): string {
  if (days === 0) return 'Daily'
  return days === 1 ? '1 day ago' : `${String(days)} days ago`
}

/** Searchable day-offset dropdown: Daily, common presets, optional Switch all, or custom n days ago. */
export function DayEditor<T extends DayNode>({
  node,
  onChange,
  side,
  onSwitchAll,
}: DayEditorProps<T>) {
  const current = node.days_ago ?? 0
  const [open, setOpen] = useState(false)
  const [search, setSearch] = useState('')
  const [customMode, setCustomMode] = useState(false)
  const [customText, setCustomText] = useState(String(current))
  const [error, setError] = useState<string | null>(null)
  const inputId = useId()
  const errorId = useId()

  function handleOpenChange(next: boolean) {
    if (next) {
      setSearch('')
      setCustomMode(false)
      setCustomText(String(current))
      setError(null)
    }
    setOpen(next)
  }

  function pick(days: number) {
    setOpen(false)
    if (days !== current) onChange(setDaysAgo(node, days))
  }

  function applyCustom() {
    const trimmed = customText.trim()
    if (!/^\d+$/.test(trimmed)) {
      setError('Enter a whole number, 0 or more')
      return
    }
    const parsed = Number(trimmed)
    if (!Number.isSafeInteger(parsed) || parsed < 0) {
      setError('Enter a whole number, 0 or more')
      return
    }
    setError(null)
    pick(parsed)
  }

  const needle = search.trim().toLowerCase()
  const visible = PRESET_DAYS.filter((d) =>
    needle === '' ? true : presetLabel(d).toLowerCase().includes(needle),
  )

  return (
    <Popover open={open} onOpenChange={handleOpenChange}>
      <PopoverTrigger asChild>
        <WordButton aria-label={`${side} days ago: ${daysAgoText(node.days_ago)}. Edit`}>
          {daysAgoText(node.days_ago)}
        </WordButton>
      </PopoverTrigger>
      <PopoverContent className="w-60 p-2" align="start">
        <div className="grid gap-1.5">
          <Input
            type="text"
            value={search}
            aria-label="Search day offset"
            placeholder="Search offset…"
            className="h-8 text-xs"
            onChange={(e) => {
              setSearch(e.target.value)
            }}
          />
          <div className="max-h-56 overflow-y-auto">
            {visible.map((days) => (
              <div key={days} className="flex items-center gap-1">
                <button
                  type="button"
                  onClick={() => {
                    pick(days)
                  }}
                  className={cn(
                    'flex-1 rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted',
                    current === days && 'bg-muted font-medium',
                  )}
                >
                  {presetLabel(days)}
                </button>
                {days === 0 && onSwitchAll !== undefined && (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-7 px-2 text-xs"
                    onClick={() => {
                      setOpen(false)
                      onSwitchAll()
                    }}
                  >
                    Switch all
                  </Button>
                )}
              </div>
            ))}
            <button
              type="button"
              onClick={() => {
                setCustomMode(true)
              }}
              className="mt-1 w-full rounded-md border-t px-2 py-1.5 text-left text-sm text-primary hover:bg-muted"
            >
              n days ago…
            </button>
          </div>
          {customMode && (
            <form
              className="grid gap-1.5 border-t pt-2"
              onSubmit={(e) => {
                e.preventDefault()
                applyCustom()
              }}
            >
              <label htmlFor={inputId} className="text-xs text-muted-foreground">
                Number of trading days ago
              </label>
              <div className="flex gap-1.5">
                <Input
                  id={inputId}
                  inputMode="numeric"
                  value={customText}
                  autoComplete="off"
                  className="h-8 text-sm"
                  aria-invalid={error !== null}
                  aria-describedby={error !== null ? errorId : undefined}
                  onChange={(e) => {
                    setCustomText(e.target.value)
                    setError(null)
                  }}
                />
                <Button type="submit" size="sm" className="h-8">
                  Apply
                </Button>
              </div>
              {error !== null && (
                <p id={errorId} role="alert" className="text-xs text-destructive">
                  {error}
                </p>
              )}
            </form>
          )}
        </div>
      </PopoverContent>
    </Popover>
  )
}
