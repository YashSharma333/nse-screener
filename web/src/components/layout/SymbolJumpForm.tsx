import { Search } from 'lucide-react'
import { useId, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { isValidSymbol } from '@/api/useStock'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'

interface Props {
  placeholder?: string
  buttonLabel?: string
  compact?: boolean
  className?: string
  onNavigate?: (symbol: string) => void
}

/** Validated symbol jump form that opens `/stock/:symbol`. Reused in navbar, mobile menu and Landing. */
export function SymbolJumpForm({
  placeholder = 'Jump to symbol (e.g. TCS, INFY)',
  buttonLabel = 'Open chart',
  compact = false,
  className,
  onNavigate,
}: Props) {
  const navigate = useNavigate()
  const inputId = useId()
  const errorId = useId()
  const [value, setValue] = useState('')
  const [error, setError] = useState<string | null>(null)

  function submit(e: React.SyntheticEvent) {
    e.preventDefault()
    const cleaned = value.trim().toUpperCase()
    if (!isValidSymbol(cleaned)) {
      setError('Enter a valid NSE symbol (letters, numbers, &, _, -; up to 20 characters).')
      return
    }
    setError(null)
    setValue('')
    onNavigate?.(cleaned)
    void navigate(`/stock/${encodeURIComponent(cleaned)}`)
  }

  return (
    <form onSubmit={submit} className={cn('grid gap-1.5', className)} aria-label="Open stock chart">
      <div className="flex items-center gap-2">
        <label htmlFor={inputId} className="sr-only">
          Stock symbol
        </label>
        <div className="relative min-w-0 flex-1">
          <Search
            className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
            aria-hidden="true"
          />
          <Input
            id={inputId}
            type="text"
            value={value}
            autoCapitalize="characters"
            autoComplete="off"
            spellCheck={false}
            placeholder={placeholder}
            aria-invalid={error !== null}
            aria-describedby={error !== null ? errorId : undefined}
            className={cn('pl-8 uppercase placeholder:normal-case', compact && 'h-8 text-xs')}
            onKeyDown={(e) => {
              // Keep typing inside a DropdownMenu from firing menu typeahead navigation, while letting Escape close it.
              if (compact && e.key !== 'Escape') e.stopPropagation()
            }}
            onChange={(e) => {
              setValue(e.target.value)
              if (error !== null) setError(null)
            }}
          />
        </div>
        <Button type="submit" size={compact ? 'sm' : 'default'} className="shrink-0">
          {buttonLabel}
        </Button>
      </div>
      {error !== null && (
        <p id={errorId} role="alert" className="text-xs text-red-700 dark:text-red-400">
          {error}
        </p>
      )}
    </form>
  )
}
