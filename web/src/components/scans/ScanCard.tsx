import { ChevronDown, ChevronRight } from 'lucide-react'
import { useId, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useCheckLines } from '@/api/hooks'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { useMessages } from '@/hooks/useMessages'
import { downloadText, jsonFileName } from '@/lib/download'
import { formatDayShort } from '@/format/dates'
import { countSwitchedOff } from '@/model/paths'
import { MAX_NAME, strategyJson, useMyScans } from '@/store/myScans'
import type { CardScan } from './types'

interface Props {
  scan: CardScan
  /** `data_date` from /api/health, used for "<n> on <date>". */
  dataDate: string | null
}

function Lines({ lines }: { lines: NonNullable<CardScan['lines']> }) {
  return (
    <ul className="grid gap-1 text-sm">
      {lines.map((l) => (
        <li
          key={l.path}
          style={{ paddingLeft: `${String(l.path === '' ? 0 : l.path.split('.').length)}rem` }}
          className={l.on ? '' : 'text-muted-foreground line-through'}
        >
          {l.text}
          {!l.on && <span className="ml-1 no-underline">(off)</span>}
        </li>
      ))}
    </ul>
  )
}

function MyRules({ scan }: { scan: CardScan }) {
  const check = useCheckLines(scan.condition, true)
  if (check.isPending) return <p className="text-sm text-muted-foreground">Reading the rules…</p>
  if (check.isError)
    return <p className="text-sm text-muted-foreground">Could not read the rules just now.</p>
  if (!check.data.ok) {
    // The check answered but refused this condition: a lasting fault, so say what it found.
    const message = check.data.errors[0]?.message
    return (
      <p className="text-sm text-red-700 dark:text-red-400">
        {message ?? 'These rules are not valid.'}
      </p>
    )
  }
  return <Lines lines={check.data.lines} />
}

/** One scan on the dashboard: summary, optional rules, and the actions for its kind. */
export function ScanCard({ scan, dataDate }: Props) {
  const headingId = useId()
  const rulesId = useId()
  const navigate = useNavigate()
  const messages = useMessages()
  const { add, remove, duplicate, exportOne } = useMyScans()
  const [expanded, setExpanded] = useState(false)
  const [confirming, setConfirming] = useState(false)

  const mine = scan.kind === 'mine'
  const off = countSwitchedOff(scan.condition)
  const day = formatDayShort(dataDate)
  const last =
    typeof scan.lastCount === 'number'
      ? day === '—'
        ? String(scan.lastCount)
        : `${String(scan.lastCount)} on ${day}`
      : 'not run yet'

  function copy() {
    if (mine) {
      const duplicated = duplicate(scan.id)
      if (duplicated === null) {
        messages.push('error', 'That scan could not be copied because it no longer exists.')
        return
      }
      void navigate(`/scan/${duplicated.id}`)
      return
    }
    // The store keeps the copy in memory even when the browser refuses to save it.
    const created = add(
      `Copy of ${scan.name}`.slice(0, MAX_NAME),
      scan.description,
      scan.condition,
      scan.id,
    )
    void navigate(`/scan/${created.id}`)
  }

  function download() {
    const text = mine ? exportOne(scan.id) : strategyJson(scan)
    downloadText(jsonFileName(scan.name), text === '' ? strategyJson(scan) : text)
  }

  return (
    <article
      aria-labelledby={headingId}
      className="grid min-w-0 gap-2 rounded-lg border bg-card p-3 text-card-foreground"
    >
      <div className="flex flex-wrap items-start gap-2">
        <h2 id={headingId} className="min-w-0 flex-1 break-words text-base font-semibold">
          {scan.name}
        </h2>
        <Badge variant={mine ? 'secondary' : 'outline'}>{mine ? 'Mine' : 'Library'}</Badge>
      </div>
      {scan.description !== '' && (
        <p className="break-words text-sm text-muted-foreground">{scan.description}</p>
      )}
      <p className="text-sm">
        <span className="text-muted-foreground">Last match: </span>
        {last}
        {off > 0 && (
          <span className="ml-3 text-amber-700 dark:text-amber-400">
            {String(off)} {off === 1 ? 'rule' : 'rules'} off
          </span>
        )}
      </p>
      <div>
        <Button
          variant="ghost"
          size="sm"
          aria-label={`${expanded ? 'Hide' : 'Show'} rules for ${scan.name}`}
          aria-expanded={expanded}
          aria-controls={rulesId}
          onClick={() => {
            setExpanded((v) => !v)
          }}
        >
          {expanded ? <ChevronDown aria-hidden="true" /> : <ChevronRight aria-hidden="true" />}
          {expanded ? 'Hide rules' : 'Show rules'}
        </Button>
        <div id={rulesId} hidden={!expanded} className="mt-1">
          {expanded && (mine ? <MyRules scan={scan} /> : <Lines lines={scan.lines ?? []} />)}
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button
          size="sm"
          aria-label={`Run ${scan.name}`}
          onClick={() => void navigate(`/scan/${scan.id}?run=1`)}
        >
          Run
        </Button>
        {mine && (
          <Button
            size="sm"
            variant="outline"
            aria-label={`Edit ${scan.name}`}
            onClick={() => void navigate(`/scan/${scan.id}`)}
          >
            Edit
          </Button>
        )}
        <Button size="sm" variant="outline" aria-label={`Copy ${scan.name}`} onClick={copy}>
          Copy
        </Button>
        <Button
          size="sm"
          variant="outline"
          aria-label={`Download JSON of ${scan.name}`}
          onClick={download}
        >
          Download JSON
        </Button>
        {mine && (
          <Button
            size="sm"
            variant="destructive"
            aria-label={`Delete ${scan.name}`}
            onClick={() => {
              setConfirming(true)
            }}
          >
            Delete
          </Button>
        )}
      </div>
      {mine && (
        <Dialog open={confirming} onOpenChange={setConfirming}>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Delete this scan?</DialogTitle>
              <DialogDescription>
                &ldquo;{scan.name}&rdquo; will be removed from this browser. This cannot be undone.
              </DialogDescription>
            </DialogHeader>
            <DialogFooter>
              <Button
                variant="outline"
                onClick={() => {
                  setConfirming(false)
                }}
              >
                Cancel
              </Button>
              <Button
                variant="destructive"
                onClick={() => {
                  remove(scan.id)
                  setConfirming(false)
                }}
              >
                Confirm
              </Button>
            </DialogFooter>
          </DialogContent>
        </Dialog>
      )}
    </article>
  )
}
