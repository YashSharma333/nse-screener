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
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-3">
        <Button
          onClick={onRun}
          disabled={active || disabledReason !== undefined}
          title={disabledReason}
        >
          Run
        </Button>
        {active && (
          <>
            <Button variant="outline" onClick={onCancel}>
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
          <div className="absolute inset-y-0 w-1/3 animate-pulse rounded bg-primary" />
        </div>
      )}
      <div role="status" className="text-sm">
        {phase === 'waiting' &&
          `Another scan is running, trying again… (attempt ${String(attempt)} of ${String(MAX_ATTEMPTS)})`}
      </div>
    </div>
  )
}
