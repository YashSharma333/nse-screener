import { Plus } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { apiPost } from '@/api/client'
import { ApiError } from '@/api/errors'
import { useAuthMe, useBacktestJobs, useBacktests, useMyScans, useScans } from '@/api/hooks'
import type { BacktestJobResponse, BacktestListItem } from '@/api/types'
import { SignInDialog } from '@/components/layout/SignInDialog'
import { Button } from '@/components/ui/button'
import { formatDay } from '@/format/dates'
import { formatChange } from '@/format/percent'
import { cn } from '@/lib/utils'

const TONE = {
  up: 'text-emerald-700 dark:text-emerald-400',
  down: 'text-red-700 dark:text-red-400',
  flat: 'text-muted-foreground',
  none: 'text-muted-foreground',
} as const

const EMPTY_HINT = 'No saved backtests yet. Click + New Backtest to queue a run.'

function SkeletonCards() {
  return (
    <div
      aria-busy="true"
      aria-label="Loading backtests"
      role="region"
      className="grid gap-3 md:grid-cols-2"
    >
      {[0, 1, 2, 3].map((i) => (
        <div key={i} className="h-36 animate-pulse rounded-lg border bg-muted" />
      ))}
    </div>
  )
}

function RunCard({ run }: { run: BacktestListItem }) {
  const s = run.summary
  const total = formatChange(s.total_return_pct)
  const drawdown = formatChange(-s.max_drawdown_pct)
  return (
    <article className="grid min-w-0 gap-2 rounded-lg border bg-card p-3 text-card-foreground">
      <h2 className="min-w-0 break-words text-base font-semibold">{run.strategy_name}</h2>
      <p className="break-words text-sm text-muted-foreground">
        {`${formatDay(run.params.start)} to ${formatDay(run.params.end)}`}
      </p>
      <p className="text-sm">
        <span className="font-medium">{`${String(s.trades)} trades`}</span>
        {` · ${String(s.win_rate)}% won`}
      </p>
      <p className="text-sm">
        <span className="text-muted-foreground">Total return </span>
        <span className={cn('font-medium', TONE[total.tone])}>{total.text}</span>
        <span className="text-muted-foreground">{' · Max drawdown '}</span>
        <span className={cn('font-medium', TONE[drawdown.tone])}>{drawdown.text}</span>
      </p>
      {run.survivorship_biased && (
        <p className="text-xs text-muted-foreground">
          Survivorship-biased: stocks that were later delisted are missing.
        </p>
      )}
      <Link
        to={`/backtests/${run.run_id}`}
        aria-label={`Open ${run.strategy_name}`}
        className="text-sm font-medium underline underline-offset-2"
      >
        Open
      </Link>
    </article>
  )
}

function JobRow({
  job,
  onCancelled,
}: {
  job: BacktestJobResponse
  onCancelled: () => void
}) {
  const [busy, setBusy] = useState(false)
  async function cancel() {
    setBusy(true)
    try {
      await apiPost<BacktestJobResponse>(`/api/backtests/jobs/${String(job.id)}/cancel`, {})
      onCancelled()
    } finally {
      setBusy(false)
    }
  }
  return (
    <li className="flex flex-wrap items-center justify-between gap-2 rounded border px-3 py-2 text-sm">
      <div className="min-w-0">
        <span className="font-medium">{job.name}</span>
        <span className="ml-2 rounded bg-muted px-1.5 py-0.5 text-xs">{job.status}</span>
        {job.error_message != null && (
          <p className="text-xs text-red-700 dark:text-red-400">{job.error_message}</p>
        )}
      </div>
      <div className="flex items-center gap-2">
        {job.status === 'completed' && job.run_id != null && (
          <Link to={`/backtests/${job.run_id}`} className="text-xs font-medium underline">
            View run
          </Link>
        )}
        {job.status === 'queued' && (
          <Button
            type="button"
            size="sm"
            variant="outline"
            disabled={busy}
            onClick={() => {
              void cancel()
            }}
          >
            Cancel
          </Button>
        )}
      </div>
    </li>
  )
}

function LauncherPanel({
  onQueued,
  onClose,
  signedIn,
}: {
  onQueued: () => void
  onClose: () => void
  signedIn: boolean
}) {
  const starterScans = useScans()
  const myScans = useMyScans(signedIn)
  const [selectedScanKey, setSelectedScanKey] = useState('')
  const [name, setName] = useState('Custom Backtest')
  const [capital, setCapital] = useState('500000')
  const [riskPercent, setRiskPercent] = useState('1')
  const [maxPositions, setMaxPositions] = useState('5')
  const [maxAllocation, setMaxAllocation] = useState('25')
  const [maxHeat, setMaxHeat] = useState('5')
  const [fixedAmount, setFixedAmount] = useState('')
  const [compoundingMode, setCompoundingMode] = useState<'fixed' | 'continuous' | 'step_ratio'>(
    'continuous',
  )
  const [stepRatio, setStepRatio] = useState('2')
  const [stopPct, setStopPct] = useState('5')
  const [targetR, setTargetR] = useState('2')
  const [partialEnabled, setPartialEnabled] = useState(false)
  const [partialFraction, setPartialFraction] = useState('0.5')
  const [partialR, setPartialR] = useState('1')
  const [moveBeAfterPartial, setMoveBeAfterPartial] = useState(true)
  const [includeDividends, setIncludeDividends] = useState(true)
  const [conditionText, setConditionText] = useState(
    JSON.stringify(
      {
        type: 'compare',
        op: '>',
        left: { type: 'field', name: 'close' },
        right: { type: 'field', name: 'open' },
      },
      null,
      2,
    ),
  )
  const [error, setError] = useState<string | null>(null)
  const [submitting, setSubmitting] = useState(false)

  async function submit() {
    setError(null)
    let condition: unknown
    try {
      condition = JSON.parse(conditionText)
    } catch {
      setError('Entry condition must be valid JSON.')
      return
    }
    const parsedFixed = fixedAmount.trim() === '' ? null : Number(fixedAmount)
    const sizing: Record<string, unknown> = {
      risk_percent: Number(riskPercent),
      max_positions: Number(maxPositions),
      max_allocation_percent: Number(maxAllocation),
      max_portfolio_heat_percent: Number(maxHeat),
      fixed_amount: parsedFixed,
      compounding_mode: compoundingMode,
      step_ratio: compoundingMode === 'step_ratio' ? Number(stepRatio) : null,
    }
    const exit: Record<string, unknown> = {
      stop_loss_type: 'percentage',
      stop_loss_value: Number(stopPct),
      target_type: 'rr_multiple',
      target_value: Number(targetR),
      partial_exit: partialEnabled
        ? {
            exit_fraction: Number(partialFraction),
            trigger_type: 'rr_multiple',
            trigger_value: Number(partialR),
            move_sl_to_breakeven_after_partial: moveBeAfterPartial,
          }
        : null,
    }
    setSubmitting(true)
    try {
      await apiPost<BacktestJobResponse>('/api/backtests/jobs', {
        name: name.trim(),
        strategy: {
          name: name.trim(),
          description: 'Submitted via Backtest Queue UI',
          entry: { condition },
          exit,
          sizing,
        },
        capital: Number(capital),
        include_dividends: includeDividends,
      })
      onQueued()
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Could not queue backtest job.')
    } finally {
      setSubmitting(false)
    }
  }

  const scanOptions = [
    ...(starterScans.data ?? []).map((s) => ({
      key: `lib:${s.id}`,
      label: `${s.name} (Starter)`,
      name: s.name,
      condition: s.condition,
    })),
    ...(myScans.data ?? []).map((s) => ({
      key: `mine:${String(s.id)}`,
      label: `${s.name} (My scan)`,
      name: s.name,
      condition: s.condition,
    })),
  ]

  function pickScan(key: string) {
    setSelectedScanKey(key)
    const chosen = scanOptions.find((o) => o.key === key)
    if (!chosen) return
    setName(chosen.name)
    setConditionText(JSON.stringify(chosen.condition, null, 2))
    setError(null)
  }

  return (
    <section aria-label="New backtest" className="rounded-lg border bg-card p-4 text-sm">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-semibold">New backtest</h2>
        <Button type="button" size="sm" variant="ghost" onClick={onClose}>
          Close
        </Button>
      </div>
      <div className="mt-3 grid gap-3">
        <p className="text-xs text-muted-foreground">
          Jobs run one at a time and pause automatically during the nightly update (17:55–19:00
          UTC).
        </p>
        <div className="grid gap-1 sm:max-w-md">
          <label htmlFor="backtest-scan-picker" className="font-medium">
            Entry rule (pick a scan)
          </label>
          <select
            id="backtest-scan-picker"
            className="rounded border bg-background px-2 py-1.5"
            value={selectedScanKey}
            onChange={(e) => {
              pickScan(e.target.value)
            }}
          >
            <option value="">Choose a starter template or saved scan…</option>
            {scanOptions.map((opt) => (
              <option key={opt.key} value={opt.key}>
                {opt.label}
              </option>
            ))}
          </select>
          <p className="text-xs text-muted-foreground">
            Need custom rules?{' '}
            <Link to="/scan/new" className="underline underline-offset-2">
              Build one in Scans
            </Link>{' '}
            and save it, then select it here.
          </p>
        </div>
        <div className="grid gap-2 sm:grid-cols-3">
          <label className="grid gap-1">
            <span>Strategy name</span>
            <input
              className="rounded border bg-background px-2 py-1"
              value={name}
              onChange={(e) => {
                setName(e.target.value)
              }}
            />
          </label>
          <label className="grid gap-1">
            <span>Capital (₹)</span>
            <input
              type="number"
              className="rounded border bg-background px-2 py-1"
              value={capital}
              onChange={(e) => {
                setCapital(e.target.value)
              }}
            />
          </label>
          <label className="grid gap-1">
            <span>Risk %</span>
            <input
              type="number"
              step="0.1"
              className="rounded border bg-background px-2 py-1"
              value={riskPercent}
              onChange={(e) => {
                setRiskPercent(e.target.value)
              }}
            />
          </label>
          <label className="grid gap-1">
            <span>Max positions</span>
            <input
              type="number"
              className="rounded border bg-background px-2 py-1"
              value={maxPositions}
              onChange={(e) => {
                setMaxPositions(e.target.value)
              }}
            />
          </label>
          <label className="grid gap-1">
            <span>Max allocation %</span>
            <input
              type="number"
              className="rounded border bg-background px-2 py-1"
              value={maxAllocation}
              onChange={(e) => {
                setMaxAllocation(e.target.value)
              }}
            />
          </label>
          <label className="grid gap-1">
            <span>Max heat %</span>
            <input
              type="number"
              step="0.5"
              className="rounded border bg-background px-2 py-1"
              value={maxHeat}
              onChange={(e) => {
                setMaxHeat(e.target.value)
              }}
            />
          </label>
          <label className="grid gap-1">
            <span>Fixed amount cap (optional)</span>
            <input
              type="number"
              placeholder="No cap"
              className="rounded border bg-background px-2 py-1"
              value={fixedAmount}
              onChange={(e) => {
                setFixedAmount(e.target.value)
              }}
            />
          </label>
          <label className="grid gap-1">
            <span>Compounding</span>
            <select
              className="rounded border bg-background px-2 py-1"
              value={compoundingMode}
              onChange={(e) => {
                setCompoundingMode(e.target.value as 'fixed' | 'continuous' | 'step_ratio')
              }}
            >
              <option value="continuous">Continuous</option>
              <option value="fixed">Fixed</option>
              <option value="step_ratio">Step ratio</option>
            </select>
          </label>
          {compoundingMode === 'step_ratio' && (
            <label className="grid gap-1">
              <span>Step ratio (.5 / .0)</span>
              <input
                type="number"
                step="0.5"
                className="rounded border bg-background px-2 py-1"
                value={stepRatio}
                onChange={(e) => {
                  setStepRatio(e.target.value)
                }}
              />
            </label>
          )}
          <label className="grid gap-1">
            <span>Stop loss %</span>
            <input
              type="number"
              step="0.5"
              className="rounded border bg-background px-2 py-1"
              value={stopPct}
              onChange={(e) => {
                setStopPct(e.target.value)
              }}
            />
          </label>
          <label className="grid gap-1">
            <span>Target R</span>
            <input
              type="number"
              step="0.5"
              className="rounded border bg-background px-2 py-1"
              value={targetR}
              onChange={(e) => {
                setTargetR(e.target.value)
              }}
            />
          </label>
        </div>
        <div className="flex flex-wrap items-center gap-4">
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={includeDividends}
              onChange={(e) => {
                setIncludeDividends(e.target.checked)
              }}
            />
            <span>Include cash dividends</span>
          </label>
          <label className="flex items-center gap-2">
            <input
              type="checkbox"
              checked={partialEnabled}
              onChange={(e) => {
                setPartialEnabled(e.target.checked)
              }}
            />
            <span>Enable 1 partial exit</span>
          </label>
        </div>
        {partialEnabled && (
          <div className="grid gap-2 rounded border p-2 sm:grid-cols-3">
            <label className="grid gap-1">
              <span>Partial fraction</span>
              <input
                type="number"
                step="0.1"
                className="rounded border bg-background px-2 py-1"
                value={partialFraction}
                onChange={(e) => {
                  setPartialFraction(e.target.value)
                }}
              />
            </label>
            <label className="grid gap-1">
              <span>Trigger (R)</span>
              <input
                type="number"
                step="0.5"
                className="rounded border bg-background px-2 py-1"
                value={partialR}
                onChange={(e) => {
                  setPartialR(e.target.value)
                }}
              />
            </label>
            <label className="flex items-center gap-2 pt-5">
              <input
                type="checkbox"
                checked={moveBeAfterPartial}
                onChange={(e) => {
                  setMoveBeAfterPartial(e.target.checked)
                }}
              />
              <span>Move SL to breakeven</span>
            </label>
          </div>
        )}
        <details className="rounded border p-2">
          <summary className="cursor-pointer text-xs font-medium text-muted-foreground">
            Advanced: edit raw entry condition JSON
          </summary>
          <textarea
            aria-label="Entry condition (JSON)"
            rows={5}
            className="mt-2 w-full rounded border bg-background p-2 font-mono text-xs"
            value={conditionText}
            onChange={(e) => {
              setConditionText(e.target.value)
            }}
          />
        </details>
        {error !== null && (
          <p role="alert" className="text-xs text-red-700 dark:text-red-400">
            {error}
          </p>
        )}
        <Button
          type="button"
          size="sm"
          className="w-fit"
          disabled={submitting}
          onClick={() => {
            void submit()
          }}
        >
          {submitting ? 'Queuing…' : 'Queue backtest'}
        </Button>
      </div>
    </section>
  )
}

export default function Backtests() {
  const auth = useAuthMe()
  const isOwner = auth.data?.role === 'owner'
  const [showAll, setShowAll] = useState(false)
  const [launcherOpen, setLauncherOpen] = useState(false)
  const [signInOpen, setSignInOpen] = useState(false)
  const runs = useBacktests(isOwner && showAll)
  const jobs = useBacktestJobs()
  const list = runs.data ?? []
  const jobList = jobs.data ?? []
  const loading = runs.isPending
  const failed = runs.isError
  const authRequired = failed && runs.error instanceof ApiError && runs.error.status === 401
  const empty = !loading && !failed && list.length === 0
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="mr-auto text-xl font-semibold">Backtests</h1>
        {isOwner && (
          <label className="flex items-center gap-2 text-sm text-muted-foreground">
            <input
              type="checkbox"
              checked={showAll}
              onChange={(e) => {
                setShowAll(e.target.checked)
              }}
            />
            <span>Show all users&apos; runs</span>
          </label>
        )}
        {!authRequired && !failed && (
          <Button
            type="button"
            size="sm"
            onClick={() => {
              setLauncherOpen((v) => !v)
            }}
          >
            <Plus className="size-4" aria-hidden="true" />
            New Backtest
          </Button>
        )}
      </div>
      {authRequired && (
        <div role="alert" className="grid justify-items-start gap-2 rounded-lg border p-4 text-sm">
          <p>Sign in to view your backtests and queue new runs.</p>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              size="sm"
              onClick={() => {
                setSignInOpen(true)
              }}
            >
              Sign in
            </Button>
            <Button asChild size="sm" variant="outline">
              <a href="/api/auth/google?next=%2Fbacktests">Continue with Google</a>
            </Button>
          </div>
          <SignInDialog open={signInOpen} onOpenChange={setSignInOpen} nextPath="/backtests" />
        </div>
      )}
      {!authRequired && !failed && launcherOpen && (
        <LauncherPanel
          signedIn={auth.data != null}
          onQueued={() => {
            void jobs.refetch()
            setLauncherOpen(false)
          }}
          onClose={() => {
            setLauncherOpen(false)
          }}
        />
      )}
      {!authRequired && jobList.length > 0 && (
        <section aria-label="Backtest queue" className="grid gap-2">
          <h2 className="text-base font-semibold">Queue</h2>
          <ul className="grid gap-2">
            {jobList.map((job) => (
              <JobRow
                key={job.id}
                job={job}
                onCancelled={() => {
                  void jobs.refetch()
                }}
              />
            ))}
          </ul>
        </section>
      )}
      {failed && !authRequired && (
        <div role="alert" className="flex flex-wrap items-center gap-2 text-sm">
          <p>
            {runs.error instanceof ApiError
              ? runs.error.detail
              : 'The backtests could not be loaded.'}
          </p>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              void runs.refetch()
            }}
          >
            Retry
          </Button>
        </div>
      )}
      {loading && <SkeletonCards />}
      {empty && (
        <p className="text-sm text-muted-foreground">{EMPTY_HINT}</p>
      )}
      {list.length > 0 && (
        <div className="grid gap-3 md:grid-cols-2">
          {list.map((run) => (
            <RunCard key={run.run_id} run={run} />
          ))}
        </div>
      )}
    </div>
  )
}
