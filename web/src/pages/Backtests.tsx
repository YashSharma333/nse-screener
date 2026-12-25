import { Plus } from 'lucide-react'
import { useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { apiPost } from '@/api/client'
import { ApiError } from '@/api/errors'
import { useAuthMe, useBacktestJobs, useBacktests } from '@/api/hooks'
import type { BacktestJobResponse, BacktestListItem } from '@/api/types'
import { StrategyBuilder } from '@/components/backtest/StrategyBuilder'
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

function RunCard({
  run,
  selected,
  onToggleCompare,
  disableCompare,
}: {
  run: BacktestListItem
  selected: boolean
  onToggleCompare: () => void
  disableCompare: boolean
}) {
  const s = run.summary
  const total = formatChange(s.total_return_pct)
  const drawdown = formatChange(-s.max_drawdown_pct)
  return (
    <article className="grid min-w-0 gap-2 rounded-lg border bg-card p-3 text-card-foreground">
      <div className="flex items-start justify-between gap-2">
        <h2 className="min-w-0 break-words text-base font-semibold">{run.strategy_name}</h2>
        <label className="flex shrink-0 items-center gap-1.5 text-xs text-muted-foreground">
          <input
            type="checkbox"
            checked={selected}
            disabled={!selected && disableCompare}
            onChange={onToggleCompare}
          />
          Compare
        </label>
      </div>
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

function CompareTable({ runs }: { runs: BacktestListItem[] }) {
  const rows: ReadonlyArray<{ label: string; value: (r: BacktestListItem) => string }> = [
    { label: 'Total return', value: (r) => formatChange(r.summary.total_return_pct).text },
    { label: 'Max drawdown', value: (r) => formatChange(-r.summary.max_drawdown_pct).text },
    { label: 'Win rate', value: (r) => `${String(r.summary.win_rate)}%` },
    { label: 'Trades', value: (r) => String(r.summary.trades) },
    { label: 'Average R', value: (r) => String(r.summary.avg_r) },
    { label: 'Avg days held', value: (r) => String(r.summary.avg_days_held) },
    { label: 'Costs (₹)', value: (r) => String(Math.round(r.summary.costs)) },
    { label: 'Dividends (₹)', value: (r) => String(Math.round(r.summary.dividends)) },
    { label: 'Final equity (₹)', value: (r) => String(Math.round(r.summary.final_equity)) },
  ]
  return (
    <section aria-label="Compare runs" className="overflow-x-auto rounded-lg border">
      <table className="w-full text-left text-sm">
        <thead className="border-b bg-muted/50 text-xs">
          <tr>
            <th className="px-3 py-2 font-medium text-muted-foreground">Metric</th>
            {runs.map((r) => (
              <th key={r.run_id} className="px-3 py-2 text-right font-semibold">
                {r.strategy_name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y">
          {rows.map((row) => (
            <tr key={row.label}>
              <th scope="row" className="px-3 py-1.5 font-normal text-muted-foreground">
                {row.label}
              </th>
              {runs.map((r) => (
                <td key={r.run_id} className="px-3 py-1.5 text-right tabular-nums">
                  {row.value(r)}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

export default function Backtests() {
  const location = useLocation()
  const prefill = location.state as { prefillName?: string; prefillEntry?: unknown } | null
  const auth = useAuthMe()
  const isOwner = auth.data?.role === 'owner'
  const [showAll, setShowAll] = useState(false)
  const [launcherOpen, setLauncherOpen] = useState(prefill?.prefillEntry !== undefined)
  const [signInOpen, setSignInOpen] = useState(false)
  const [compareIds, setCompareIds] = useState<string[]>([])
  const runs = useBacktests(isOwner && showAll)
  const jobs = useBacktestJobs()
  const list = runs.data ?? []
  const compareRuns = list.filter((r) => compareIds.includes(r.run_id))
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
        <StrategyBuilder
          signedIn={auth.data != null}
          hasActiveJob={jobList.some((j) => j.status === 'running' || j.status === 'queued')}
          initialName={prefill?.prefillName}
          initialEntry={prefill?.prefillEntry}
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
      {empty && <p className="text-sm text-muted-foreground">{EMPTY_HINT}</p>}
      {compareRuns.length >= 2 && <CompareTable runs={compareRuns} />}
      {list.length > 0 && (
        <div className="grid gap-3 md:grid-cols-2">
          {list.map((run) => {
            const selected = compareIds.includes(run.run_id)
            return (
              <RunCard
                key={run.run_id}
                run={run}
                selected={selected}
                disableCompare={compareIds.length >= 3}
                onToggleCompare={() => {
                  setCompareIds((prev) =>
                    prev.includes(run.run_id)
                      ? prev.filter((id) => id !== run.run_id)
                      : prev.length < 3
                        ? [...prev, run.run_id]
                        : prev,
                  )
                }}
              />
            )
          })}
        </div>
      )}
    </div>
  )
}
