import { useEffect, useId, useState, type KeyboardEvent } from 'react'
import { Input } from '@/components/ui/input'
import { cn } from '@/lib/utils'

export interface PickerEntry {
  id: string
  section: string
  /** Shown as text (never markup) and matched against the search. */
  label: string
}

export interface PickerSearchProps<E extends PickerEntry> {
  entries: readonly E[]
  onPick: (entry: E) => void
  /** Section names in the order to show them. */
  sections: readonly string[]
}

/** A search box over a list of choices: type to filter, arrows to move, Enter to pick. */
export function PickerSearch<E extends PickerEntry>({
  entries,
  onPick,
  sections,
}: PickerSearchProps<E>) {
  const [query, setQuery] = useState('')
  const [active, setActive] = useState(0)
  const base = useId()
  const needle = query.trim().toLowerCase()
  const shown =
    needle === '' ? entries : entries.filter((e) => e.label.toLowerCase().includes(needle))
  // one flat list in section order, so the arrows walk what is on screen
  const ordered = sections.flatMap((s) => shown.filter((e) => e.section === s))
  const current = Math.min(active, ordered.length - 1)
  const optionId = (e: PickerEntry) =>
    `${base}-${String(entries.indexOf(e as E))}-${e.id.replace(/[^a-zA-Z0-9_-]/g, '_')}`
  const activeEntry = ordered[current]

  function move(by: number) {
    if (ordered.length === 0) return
    setActive(Math.max(0, Math.min(ordered.length - 1, current + by)))
  }

  // scroll the active choice into view only when the active choice changes
  const activeId = activeEntry === undefined ? null : optionId(activeEntry)
  useEffect(() => {
    if (activeId === null) return
    const node = document.getElementById(activeId)
    if (node !== null && 'scrollIntoView' in node) node.scrollIntoView({ block: 'nearest' })
  }, [activeId])

  function onKeyDown(e: KeyboardEvent) {
    // an input method is choosing characters (Safari reports keyCode 229): Enter is theirs
    // eslint-disable-next-line @typescript-eslint/no-deprecated -- only keyCode says so in Safari
    if (e.nativeEvent.isComposing || e.nativeEvent.keyCode === 229) return
    if (e.key === 'Home' || e.key === 'End') {
      // inside typed text these keys move the caret; they jump in the list only at the edge or when empty
      const box = e.currentTarget as HTMLInputElement
      const atEdge =
        box.value === '' ||
        (e.key === 'Home' ? box.selectionStart === 0 : box.selectionEnd === box.value.length)
      if (ordered.length === 0 || !atEdge) return
      e.preventDefault()
      setActive(e.key === 'Home' ? 0 : ordered.length - 1)
    } else if (e.key === 'ArrowDown') {
      e.preventDefault()
      move(1)
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      move(-1)
    } else if (e.key === 'Enter') {
      e.preventDefault()
      if (activeEntry !== undefined) onPick(activeEntry)
    }
  }

  return (
    <div className="grid gap-2">
      <Input
        role="combobox"
        aria-label="Search rules to add"
        aria-expanded={ordered.length > 0}
        aria-controls={`${base}-list`}
        aria-activedescendant={activeEntry === undefined ? undefined : optionId(activeEntry)}
        aria-autocomplete="list"
        autoComplete="off"
        placeholder="Search: rsi, close, max…"
        value={query}
        onChange={(e) => {
          setQuery(e.target.value)
          setActive(0)
        }}
        onKeyDown={onKeyDown}
      />
      <div
        id={`${base}-list`}
        role="listbox"
        aria-label="Choices"
        className="max-h-72 overflow-y-auto"
      >
        {ordered.length === 0 && (
          <p role="status" className="p-2 text-sm text-muted-foreground">
            Nothing matches
          </p>
        )}
        {sections.map((section) => {
          const items = ordered.filter((e) => e.section === section)
          if (items.length === 0) return null
          return (
            <div key={section} role="group" aria-label={section}>
              <p aria-hidden className="px-2 pt-2 text-xs font-medium text-muted-foreground">
                {section}
              </p>
              {items.map((e) => {
                const isActive = e === activeEntry
                return (
                  <div
                    key={e.id}
                    id={optionId(e)}
                    role="option"
                    tabIndex={-1}
                    aria-selected={isActive}
                    className={cn(
                      'cursor-default rounded-md px-2 py-1.5 text-sm',
                      isActive && 'bg-muted font-medium',
                    )}
                    onMouseMove={() => {
                      setActive(ordered.indexOf(e))
                    }}
                    onClick={() => {
                      onPick(e)
                    }}
                    onKeyDown={(k) => {
                      if (k.key === 'Enter') onPick(e)
                    }}
                  >
                    {e.label}
                  </div>
                )
              })}
            </div>
          )
        })}
      </div>
    </div>
  )
}
