import { Search } from 'lucide-react'
import { useEffect, useId, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { apiGet } from '@/api/client'
import { isValidSymbol } from '@/api/useStock'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { useDebouncedValue } from '@/hooks/useDebouncedValue'
import { cn } from '@/lib/utils'

interface SearchResponse {
  query: string
  symbols: string[]
}

interface Props {
  placeholder?: string
  buttonLabel?: string
  compact?: boolean
  className?: string
  onNavigate?: (symbol: string) => void
}

/** Symbol search combobox with prefix-first autocomplete opening `/stock/:symbol`. */
export function SymbolJumpForm({
  placeholder = 'Search symbol (e.g. REL, TCS)',
  buttonLabel = 'Open chart',
  compact = false,
  className,
  onNavigate,
}: Props) {
  const navigate = useNavigate()
  const inputId = useId()
  const listId = useId()
  const errorId = useId()
  const [value, setValue] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [suggestions, setSuggestions] = useState<string[]>([])
  const [open, setOpen] = useState(false)
  const [activeIndex, setActiveIndex] = useState(-1)
  const debounced = useDebouncedValue(value.trim().toUpperCase(), 150)

  useEffect(() => {
    if (debounced.length === 0) return
    const controller = new AbortController()
    apiGet<SearchResponse>(
      `/api/stocks/search?q=${encodeURIComponent(debounced)}&limit=25`,
      { signal: controller.signal },
    )
      .then((res) => {
        setSuggestions(res.symbols)
        setOpen(res.symbols.length > 0)
        setActiveIndex(-1)
      })
      .catch(() => {
        // Ignore aborted or offline autocomplete requests; direct submit still works.
      })
    return () => {
      controller.abort()
    }
  }, [debounced])

  function goTo(symbol: string) {
    const cleaned = symbol.trim().toUpperCase()
    if (!isValidSymbol(cleaned)) {
      setError('Enter a valid NSE symbol (letters, numbers, &, _, -; up to 20 characters).')
      return
    }
    setError(null)
    setValue('')
    setSuggestions([])
    setOpen(false)
    setActiveIndex(-1)
    onNavigate?.(cleaned)
    void navigate(`/stock/${encodeURIComponent(cleaned)}`)
  }

  function submit(e: React.SyntheticEvent) {
    e.preventDefault()
    const picked = activeIndex >= 0 ? suggestions[activeIndex] : undefined
    goTo(picked ?? value)
  }

  function handleKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'ArrowDown' && suggestions.length > 0) {
      e.preventDefault()
      setOpen(true)
      setActiveIndex((prev) => (prev + 1) % suggestions.length)
      if (compact) e.stopPropagation()
      return
    }
    if (e.key === 'ArrowUp' && suggestions.length > 0) {
      e.preventDefault()
      setOpen(true)
      setActiveIndex((prev) => (prev <= 0 ? suggestions.length - 1 : prev - 1))
      if (compact) e.stopPropagation()
      return
    }
    if (e.key === 'Escape') {
      setOpen(false)
      setActiveIndex(-1)
      return
    }
    // Keep typing inside a DropdownMenu from firing menu typeahead navigation.
    if (compact) e.stopPropagation()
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
            role="combobox"
            aria-expanded={open}
            aria-controls={listId}
            aria-autocomplete="list"
            value={value}
            autoCapitalize="characters"
            autoComplete="off"
            spellCheck={false}
            placeholder={placeholder}
            aria-invalid={error !== null}
            aria-describedby={error !== null ? errorId : undefined}
            className={cn('pl-8 uppercase placeholder:normal-case', compact && 'h-8 text-xs')}
            onKeyDown={handleKeyDown}
            onChange={(e) => {
              const next = e.target.value
              setValue(next)
              if (next.trim().length === 0) {
                setSuggestions([])
                setOpen(false)
                setActiveIndex(-1)
              }
              if (error !== null) setError(null)
            }}
          />
          {!compact && open && suggestions.length > 0 && (
            <ul
              id={listId}
              role="listbox"
              aria-label="Matching symbols"
              className="absolute left-0 right-0 z-50 mt-1 max-h-60 overflow-y-auto rounded-md border bg-popover p-1 text-popover-foreground shadow-md"
            >
              {suggestions.map((symbol, index) => (
                <li
                  key={symbol}
                  role="option"
                  aria-selected={index === activeIndex}
                  className={cn(
                    'cursor-pointer rounded px-2 py-1.5 text-sm font-medium',
                    index === activeIndex ? 'bg-accent text-accent-foreground' : 'hover:bg-accent',
                  )}
                  onMouseDown={(e) => {
                    e.preventDefault()
                    goTo(symbol)
                  }}
                >
                  {symbol}
                </li>
              ))}
            </ul>
          )}
        </div>
        <Button type="submit" size={compact ? 'sm' : 'default'} className="shrink-0">
          {buttonLabel}
        </Button>
      </div>
      {compact && open && suggestions.length > 0 && (
        <ul
          id={listId}
          role="listbox"
          aria-label="Matching symbols"
          className="mt-1 max-h-60 w-full overflow-y-auto rounded-md border bg-popover p-1 text-popover-foreground shadow-sm"
        >
          {suggestions.map((symbol, index) => (
            <li
              key={symbol}
              role="option"
              aria-selected={index === activeIndex}
              className={cn(
                'cursor-pointer rounded px-2 py-1.5 text-sm font-medium',
                index === activeIndex ? 'bg-accent text-accent-foreground' : 'hover:bg-accent',
              )}
              onMouseDown={(e) => {
                e.preventDefault()
                goTo(symbol)
              }}
            >
              {symbol}
            </li>
          ))}
        </ul>
      )}
      {error !== null && (
        <p id={errorId} role="alert" className="text-xs text-red-700 dark:text-red-400">
          {error}
        </p>
      )}
    </form>
  )
}
