import { Link } from 'react-router-dom'
import { ApiError } from '@/api/errors'
import { useBacktests } from '@/api/hooks'
import type { BacktestListItem } from '@/api/types'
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

const COMMAND = 'python -m src.backtest.cli run <strategy>'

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

export default function Backtests() {
  const runs = useBacktests()
  const list = runs.data ?? []
  const loading = runs.isPending
  const failed = runs.isError
  const authRequired = failed && runs.error instanceof ApiError && runs.error.status === 401
  const empty = !loading && !failed && list.length === 0
  return (
    <div className="grid gap-4">
      <h1 className="text-xl font-semibold">Backtests</h1>
      {authRequired && (
        <div role="alert" className="grid justify-items-start gap-2 rounded-lg border p-4 text-sm">
          <p>Sign in with Google to view backtests.</p>
          <Button asChild size="sm">
            <a href="/api/auth/google?next=%2Fbacktests">Sign in with Google</a>
          </Button>
        </div>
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
        <div className="grid gap-1 text-sm">
          <p className="text-muted-foreground">No saved backtests yet. Run one on the server:</p>
          <code className="w-fit max-w-full break-words rounded bg-muted px-2 py-1">{COMMAND}</code>
        </div>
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
