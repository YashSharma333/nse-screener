import { useId, useState } from 'react'
import { WordButton } from './WordButton'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'

export interface NumberEditorProps {
  value: number
  /** What the number is, for the accessible names: "Length of SMA". */
  label: string
  onApply: (value: number) => void
  /** Whole numbers only (lengths, days ago). */
  integer?: boolean
  /** Smallest allowed value. */
  min?: number
  /** Text on the button when it should differ from the number ("5 days ago"). */
  display?: string
}

/** Reads typed text as a number: integers and decimals; null when it is not one. */
export function parseNumber(text: string): number | null {
  const t = text.trim()
  if (!/^[+-]?(\d+\.?\d*|\.\d+)$/.test(t)) return null
  const n = Number(t)
  return Number.isFinite(n) ? n : null
}

// The catalog gives no minimum or maximum for a number, so only the shape is checked here
// (a number, whole when the parameter is an int); the server checks the range when the rule runs.
/** A number word: click it to edit. Enter applies, Escape cancels, a bad entry keeps the old value. */
export function NumberEditor({
  value,
  label,
  onApply,
  integer = false,
  min,
  display,
}: NumberEditorProps) {
  const [open, setOpen] = useState(false)
  const [text, setText] = useState(String(value))
  const [error, setError] = useState<string | null>(null)
  const errorId = useId()

  function change(next: boolean) {
    if (next) {
      setText(String(value))
      setError(null)
    }
    setOpen(next)
  }

  function apply() {
    const n = parseNumber(text)
    const problem =
      n === null
        ? 'Enter a number'
        : integer && !Number.isInteger(n)
          ? 'Enter a whole number'
          : min !== undefined && n < min
            ? `Enter ${String(min)} or more`
            : null
    if (n === null || problem !== null) {
      setError(problem)
      return
    }
    setError(null)
    setOpen(false)
    if (n !== value) onApply(n)
  }

  return (
    <Popover open={open} onOpenChange={change}>
      <PopoverTrigger asChild>
        <WordButton aria-label={`${label}: ${display ?? String(value)}. Edit`}>
          {display ?? String(value)}
        </WordButton>
      </PopoverTrigger>
      <PopoverContent className="w-56">
        <form
          className="flex flex-col gap-2"
          onSubmit={(e) => {
            e.preventDefault()
            apply()
          }}
        >
          <label className="text-xs text-muted-foreground" htmlFor={`${errorId}-in`}>
            {label}
          </label>
          <Input
            id={`${errorId}-in`}
            inputMode="decimal"
            value={text}
            autoComplete="off"
            aria-invalid={error !== null}
            aria-describedby={error !== null ? errorId : undefined}
            onChange={(e) => {
              setText(e.target.value)
              setError(null)
            }}
          />
          {error !== null && (
            <p id={errorId} role="alert" className="text-sm text-destructive">
              {error}
            </p>
          )}
          <div className="flex gap-2">
            <Button type="submit" size="sm">
              Apply
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={() => {
                change(false)
              }}
            >
              Cancel
            </Button>
          </div>
        </form>
      </PopoverContent>
    </Popover>
  )
}
