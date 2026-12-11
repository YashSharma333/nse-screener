import { useEffect, useId, useRef } from 'react'
import { Button } from '@/components/ui/button'
import { MAX_ATTEMPTS, type ScanPhase } from '@/api/useScan'

export interface RunBarProps {
  phase: ScanPhase
  elapsedSeconds: number
  /** POSTs made so far. */
  attempt: number
  onRun: () => void
  onCancel: () => void
  /** Why Run is unavailable (disables Run; shown as its title). */
  disabledReason?: string
}

export function RunBar({
  phase,
  elapsedSeconds,
  attempt,
  onRun,
  onCancel,
  disabledReason,
}: RunBarProps) {
  const active = phase === 'running' || phase === 'waiting'
  const reasonId = useId()
  const runRef = useRef<HTMLButtonElement>(null)
  const cancelRef = useRef<HTMLButtonElement>(null)
  const cancelHadFocus = useRef(false)
  const wasActive = useRef(false)

  // Run is disabled while a scan runs, so keep keyboard focus useful: Cancel while active,
  // and back to Run afterwards only if focus was on Cancel (never steal it from elsewhere).
  useEffect(() => {
    if (active && !wasActive.current) {
      const focused = document.activeElement
      if (focused === runRef.current || focused === document.body || focused === null) {
        cancelRef.current?.focus()
      }
    } else if (!active && wasActive.current && cancelHadFocus.current) {
      runRef.current?.focus()
      cancelHadFocus.current = false
    }
    wasActive.current = active
  }, [active])
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-3">
        <Button
          ref={runRef}
          aria-describedby={disabledReason === undefined ? undefined : reasonId}
          onClick={onRun}
          disabled={active || disabledReason !== undefined}
          title={disabledReason}
        >
          Run
        </Button>
        {disabledReason !== undefined && (
          <span id={reasonId} className="text-sm text-muted-foreground">
            {disabledReason}
          </span>
        )}
        {active && (
          <>
            <Button
              ref={cancelRef}
              variant="outline"
              onClick={onCancel}
              onFocus={() => {
                cancelHadFocus.current = true
              }}
              onBlur={() => {
                cancelHadFocus.current = false
              }}
            >
              Cancel
            </Button>
            <span className="text-sm text-muted-foreground">
              Scanning… {String(elapsedSeconds)} s
            </span>
          </>
        )}
      </div>
      {active && (
        <div
          role="progressbar"
          aria-label="Scan in progress"
          aria-busy="true"
          className="relative h-1.5 w-full overflow-hidden rounded bg-muted"
        >
          <div className="absolute inset-y-0 w-1/3 animate-pulse rounded bg-primary motion-reduce:animate-none" />
        </div>
      )}
      <div role="status" className="text-sm">
        {phase === 'waiting' &&
          `Another scan is running, trying again… (attempt ${String(attempt)} of ${String(MAX_ATTEMPTS)})`}
      </div>
    </div>
  )
}
