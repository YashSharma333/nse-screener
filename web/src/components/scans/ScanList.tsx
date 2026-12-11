import { useEffect, useRef, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { ScanCard } from './ScanCard'
import type { CardScan } from './types'

const PAGE = 20

/**
 * Search matches the name, the description and (library scans) the rule text. My scans are matched
 * on name and description only: their rule text is fetched from the API when a card is expanded,
 * so it is not available for searching without one request per scan.
 */
function matches(scan: CardScan, q: string): boolean {
  if (q === '') return true
  const haystack = [scan.name, scan.description, ...(scan.lines ?? []).map((l) => l.text)]
  return haystack.some((t) => t.toLowerCase().includes(q))
}

interface Props {
  scans: CardScan[]
  dataDate: string | null
}

/** Search box, the cards (20 at first, 20 more per click) and a live "Showing x of y". */
export function ScanList({ scans, dataDate }: Props) {
  const [query, setQuery] = useState('')
  const [limit, setLimit] = useState(PAGE)
  const searchRef = useRef<HTMLInputElement>(null)
  const statusRef = useRef<HTMLParagraphElement>(null)
  const focusStatus = useRef(false)
  const previousCount = useRef(scans.length)
  const q = query.trim().toLowerCase()
  const found = scans.filter((s) => matches(s, q))
  const shown = found.slice(0, limit)

  useEffect(() => {
    // A scan was deleted and its card is gone: keep keyboard users on the page.
    if (scans.length < previousCount.current) searchRef.current?.focus()
    previousCount.current = scans.length
  }, [scans.length])

  useEffect(() => {
    // "Show more" removed its own button: move focus to the count line.
    if (focusStatus.current && shown.length >= found.length) statusRef.current?.focus()
    focusStatus.current = false
  })

  return (
    <section aria-label="Scans" className="grid gap-3">
      <Input
        ref={searchRef}
        type="search"
        aria-label="Search scans"
        placeholder="Search by name, description or rule"
        value={query}
        onChange={(e) => {
          setQuery(e.target.value)
          setLimit(PAGE)
        }}
      />
      {found.length === 0 && (
        <p role="status" className="text-sm text-muted-foreground">
          No scans match &ldquo;{query.trim()}&rdquo;.
        </p>
      )}
      <div className="grid gap-3 md:grid-cols-2">
        {shown.map((s) => (
          <ScanCard key={`${s.kind}-${s.id}`} scan={s} dataDate={dataDate} />
        ))}
      </div>
      {found.length > PAGE && (
        <div className="flex flex-wrap items-center gap-3">
          <p ref={statusRef} tabIndex={-1} role="status" className="text-sm text-muted-foreground">
            Showing {String(shown.length)} of {String(found.length)}
          </p>
          {shown.length < found.length && (
            <Button
              variant="outline"
              onClick={() => {
                focusStatus.current = true
                setLimit((n) => n + PAGE)
              }}
            >
              Show more
            </Button>
          )}
        </div>
      )}
    </section>
  )
}
