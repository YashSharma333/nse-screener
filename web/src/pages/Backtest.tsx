import { useCallback, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { apiGet } from '@/api/client'
import { ApiError } from '@/api/errors'
import { useBacktest, useBacktestEquity } from '@/api/hooks'
import type {
  BacktestRunResponse,
  BacktestStatsWithMetrics,
  BacktestTradesResponse,
  OverallMetrics,
  PerformanceAverages,
} from '@/api/types'
import { EquityChart } from '@/components/backtest/EquityChart'
import { TradesTable } from '@/components/backtest/TradesTable'
import { StockDrawer } from '@/components/stock/StockDrawer'
import type { TradeOverlay } from '@/components/stock/PriceChart'
import { Button } from '@/components/ui/button'
import { formatDay } from '@/format/dates'
import { formatPlainNumber, formatRupees } from '@/format/money'
import { formatChange } from '@/format/percent'
import { downloadText } from '@/lib/download'
import { cn } from '@/lib/utils'

const TONE = {
  up: 'text-emerald-700 dark:text-emerald-400',
  down: 'text-red-700 dark:text-red-400',
  flat: '',
  none: '',
} as const
const ALL_SERIES = ['EQ', 'BE', 'BZ', 'SM', 'ST']

const money = (n: number) => (n < 0 ? `−₹${formatRupees(-n)}` : `₹${formatRupees(n)}`)

function Tile({ label, value, tone = '' }: { label: string; value: string; tone?: string }) {
  return (
    <div className="grid min-w-0 gap-0.5 rounded-lg border bg-card p-3">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className={cn('break-words text-base font-semibold', tone)}>{value}</dd>
    </div>
  )
}

function Summary({
  run,
  includeDividends,
}: {
  run: BacktestRunResponse
  includeDividends: boolean
}) {
  const s = run.summary as BacktestStatsWithMetrics
  const price = formatChange(s.price_return_pct)
  const total = formatChange(s.total_return_pct)
  const drawdown = formatChange(-s.max_drawdown_pct)
  const shownNet = includeDividends ? s.net_pnl : s.net_pnl - s.dividends
  const shownFinal = includeDividends ? s.final_equity : s.final_equity - s.dividends
  const shownReturn = includeDividends ? total : price
  return (
    <dl data-testid="summary" className="grid grid-cols-2 gap-2 md:grid-cols-4">
      <Tile label="Trades" value={formatRupees(s.trades)} />
      <Tile label="Win rate" value={`${String(s.win_rate)}%`} />
      <Tile label="Net profit" value={money(shownNet)} tone={shownNet < 0 ? TONE.down : ''} />
      <Tile label="Costs" value={money(s.costs)} />
      <Tile label="Dividends" value={money(includeDividends ? s.dividends : 0)} />
      <Tile label="Price return" value={price.text} tone={TONE[price.tone]} />
      <Tile label="Total return" value={shownReturn.text} tone={TONE[shownReturn.tone]} />
      <Tile label="Max drawdown" value={drawdown.text} tone={TONE[drawdown.tone]} />
      <Tile label="Average R" value={formatPlainNumber(s.avg_r)} />
      <Tile label="Average days held" value={formatPlainNumber(s.avg_days_held)} />
      <Tile label="Final equity" value={money(shownFinal)} />
    </dl>
  )
}

function MetricTable({
  title,
  rows,
}: {
  title: string
  rows: ReadonlyArray<readonly [string, string]>
}) {
  return (
    <section aria-label={title} className="overflow-hidden rounded-lg border">
      <h3 className="border-b bg-muted px-3 py-2 text-sm font-semibold">{title}</h3>
      <table className="w-full text-sm">
        <tbody>
          {rows.map(([label, value]) => (
            <tr key={label} className="border-b last:border-b-0">
              <th scope="row" className="px-3 py-1.5 text-left font-normal text-muted-foreground">
                {label}
              </th>
              <td className="px-3 py-1.5 text-right font-medium tabular-nums">{value}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

const optNum = (value: number | null, suffix = '') =>
  value === null ? '—' : `${formatPlainNumber(value)}${suffix}`

function DetailedMetrics({
  overall,
  averages,
}: {
  overall: OverallMetrics
  averages: PerformanceAverages
}) {
  const overallRows: ReadonlyArray<readonly [string, string]> = [
    ['Total Trades', formatRupees(overall.total_trades)],
    ['Winning Trades', formatRupees(overall.winning_trades)],
    ['Losing Trades', formatRupees(overall.losing_trades)],
    ['Win Rate %', `${formatPlainNumber(overall.win_rate_pct)}%`],
    ['Total Net P&L', money(overall.total_net_pnl)],
    ['Total Return on Capital (%)', `${formatPlainNumber(overall.total_return_on_capital_pct)}%`],
    ['Expectancy per Trade (₹)', money(overall.expectancy_per_trade)],
    ['Max Winning Streak', String(overall.max_winning_streak)],
    ['Max Losing Streak', String(overall.max_losing_streak)],
    ['Peak P&L', money(overall.peak_pnl)],
    ['Max Drawdown (₹)', money(overall.max_drawdown_rs)],
    ['Max Drawdown (%)', `${formatPlainNumber(overall.max_drawdown_pct)}%`],
  ]
  const averageRows: ReadonlyArray<readonly [string, string]> = [
    ['Average Winner (%)', `${formatPlainNumber(averages.avg_winner_pct)}%`],
    ['Average Winner (₹)', money(averages.avg_winner_rs)],
    ['Average Loser (%)', `${formatPlainNumber(averages.avg_loser_pct)}%`],
    ['Average Loser (₹)', money(averages.avg_loser_rs)],
    ['Payoff Ratio', optNum(averages.payoff_ratio)],
    ['Avg Realized R:R (Winners)', formatPlainNumber(averages.avg_realized_rr_winners)],
    ['Average Holding Period (All Trades)', `${formatPlainNumber(averages.avg_holding_days_all)} d`],
    [
      'Average Holding Period (Winners)',
      `${formatPlainNumber(averages.avg_holding_days_winners)} d`,
    ],
    [
      'Average Holding Period (Losers)',
      `${formatPlainNumber(averages.avg_holding_days_losers)} d`,
    ],
    ['Profit Factor', optNum(averages.profit_factor)],
    [
      'Average Initial Risk (₹)',
      averages.avg_initial_risk_rs === null ? '—' : money(averages.avg_initial_risk_rs),
    ],
    ['Average Initial Risk %', optNum(averages.avg_initial_risk_pct, '%')],
    ['Expectancy in R', `${formatPlainNumber(averages.expectancy_r)}R`],
    ['Average Realized R (Winners)', `${formatPlainNumber(averages.avg_realized_r_winners)}R`],
    ['Average Realized R (Losers)', `${formatPlainNumber(averages.avg_realized_r_losers)}R`],
  ]
  return (
    <div data-testid="metrics-27" className="grid gap-4 md:grid-cols-2">
      <MetricTable title="Overall Metrics" rows={overallRows} />
      <MetricTable title="Performance Averages" rows={averageRows} />
    </div>
  )
}

function HowItWasRun({ run }: { run: BacktestRunResponse }) {
  return (
    <details className="rounded-lg border p-3 text-sm">
      <summary className="cursor-pointer font-medium">How this was run</summary>
      <div className="mt-3 grid gap-4">
        <section aria-label="Cost rates">
          <h3 className="mb-1 font-medium">Cost rates used</h3>
          <dl className="grid gap-x-4 gap-y-1 sm:grid-cols-[max-content_1fr]">
            {Object.entries(run.cost_rates).map(([name, value]) => (
              <div key={name} className="contents">
                <dt className="text-muted-foreground">{name}</dt>
                <dd className="min-w-0 break-words">{String(value)}</dd>
              </div>
            ))}
          </dl>
        </section>
        <section aria-label="Signals not traded">
          <h3 className="mb-1 font-medium">{`Signals: ${formatRupees(run.signals)}; not traded:`}</h3>
          <dl className="grid gap-x-4 gap-y-1 sm:grid-cols-[max-content_1fr]">
            {Object.entries(run.skipped).map(([name, count]) => (
              <div key={name} className="contents">
                <dt className="text-muted-foreground">{name}</dt>
                <dd>{formatRupees(count)}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-2">
            {`${formatRupees(run.dividends_unparsed)} dividend rows could not be read and ${formatRupees(run.dividends_ignored)} are not stock dividends (interest, distributions), so none of them were credited.`}
          </p>
        </section>
        <section aria-label="Strategy">
          <h3 className="mb-1 font-medium">Strategy</h3>
          <pre className="max-h-96 overflow-auto rounded bg-muted p-2 text-xs">
            {JSON.stringify(run.spec, null, 2)}
          </pre>
        </section>
      </div>
    </details>
  )
}

export default function Backtest() {
  const { id = '' } = useParams()
  const run = useBacktest(id)
  const equity = useBacktestEquity(id)
  const [openSymbol, setOpenSymbol] = useState<string | null>(null)
  const [openOverlay, setOpenOverlay] = useState<TradeOverlay | null>(null)
  const [symbols, setSymbols] = useState<string[]>([])
  const [includeDividends, setIncludeDividends] = useState(true)
  const [exporting, setExporting] = useState(false)
  // The table reports its symbols after every page; an unchanged list must not set state again.
  const rememberSymbols = useCallback((next: string[]) => {
    setSymbols((prev) =>
      prev.length === next.length && prev.every((symbol, i) => symbol === next[i]) ? prev : next,
    )
  }, [])

  async function downloadTradesCsv(runId: string, totalTrades: number) {
    setExporting(true)
    try {
      const headers = [
        'symbol',
        'series',
        'entry_date',
        'exit_date',
        'entry_price',
        'exit_price',
        'shares',
        'exit_reason',
        'gross_pnl',
        'costs',
        'dividends',
        'net_pnl',
        'r_multiple',
        'days_held',
      ]
      const lines = [headers.join(',')]
      const pageSize = 500
      for (let offset = 0; offset < Math.max(totalTrades, pageSize); offset += pageSize) {
        const res = await apiGet<BacktestTradesResponse>(
          `/api/backtests/${encodeURIComponent(runId)}/trades?limit=${String(pageSize)}&offset=${String(offset)}&sort=entry_date&descending=false`,
        )
        for (const t of res.trades) {
          const row = t as Record<string, unknown>
          lines.push(headers.map((h) => JSON.stringify(row[h] ?? '')).join(','))
        }
        if (res.trades.length < pageSize) break
      }
      downloadText(`backtest-${runId}-trades.csv`, `${lines.join('\n')}\n`, 'text/csv')
    } finally {
      setExporting(false)
    }
  }

  if (run.isPending) {
    return (
      <div className="grid gap-2">
        <h1 className="text-xl font-semibold">Backtest</h1>
        <p className="text-sm text-muted-foreground">Loading backtest…</p>
      </div>
    )
  }
  if (run.isError) {
    const unauthorized = run.error instanceof ApiError && run.error.status === 401
    if (unauthorized) {
      return (
        <div className="grid gap-3">
          <h1 className="text-xl font-semibold">Backtest</h1>
          <div role="alert" className="grid justify-items-start gap-2 rounded-lg border p-4 text-sm">
            <p>Sign in with Google to view backtests.</p>
            <Button asChild size="sm">
              <a href={`/api/auth/google?next=${encodeURIComponent(`/backtests/${id}`)}`}>
                Sign in with Google
              </a>
            </Button>
          </div>
        </div>
      )
    }
    const unknown = run.error instanceof ApiError && run.error.status === 404
    if (unknown) {
      return (
        <div className="grid gap-2">
          <h1 className="text-xl font-semibold">Backtest not found</h1>
          <p className="text-sm">We cannot find that backtest.</p>
          <Link to="/backtests" className="text-sm underline">
            Back to Backtests
          </Link>
        </div>
      )
    }
    return (
      <div className="grid gap-2">
        <h1 className="text-xl font-semibold">Backtest</h1>
        <div role="alert" className="flex flex-wrap items-center gap-2 text-sm">
          <p>
            {run.error instanceof ApiError ? run.error.detail : 'The backtest could not be loaded.'}
          </p>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              void run.refetch()
            }}
          >
            Retry
          </Button>
        </div>
      </div>
    )
  }

  const data = run.data
  const p = data.params
  return (
    <div className="grid gap-4">
      <header className="grid gap-1">
        <h1 className="break-words text-xl font-semibold">{data.strategy_name}</h1>
        <p data-testid="run-facts" className="text-sm text-muted-foreground">
          {`${formatDay(p.start)} to ${formatDay(p.end)} · capital ₹${formatRupees(p.capital)} · ${p.series === null ? 'all series' : p.series.join(', ')} · capital gains tax ${p.include_stcg ? 'on' : 'off'} · data to ${formatDay(data.data_date)} · code ${data.code_version} · run ${data.run_id}`}
        </p>
      </header>
      <p
        role="note"
        className="rounded-md border border-amber-300 bg-amber-50 p-2 text-sm text-amber-900 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-200"
      >
        Survivorship-biased: there is no list of which stocks were tradable on each day, so stocks
        that were later delisted are missing and results look better than they would have been.
      </p>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-xs font-medium text-muted-foreground">Return basis:</span>
        <Button
          type="button"
          size="sm"
          variant={includeDividends ? 'default' : 'outline'}
          onClick={() => {
            setIncludeDividends(true)
          }}
        >
          With Dividends
        </Button>
        <Button
          type="button"
          size="sm"
          variant={includeDividends ? 'outline' : 'default'}
          onClick={() => {
            setIncludeDividends(false)
          }}
        >
          Price-Only
        </Button>
        <Button
          type="button"
          size="sm"
          variant="outline"
          className="ml-auto"
          disabled={exporting}
          onClick={() => {
            void downloadTradesCsv(data.run_id, data.summary.trades)
          }}
        >
          {exporting ? 'Exporting…' : 'Download Trades CSV'}
        </Button>
      </div>
      <Summary run={data} includeDividends={includeDividends} />
      <section aria-label="Equity curve" className="grid gap-2">
        <h2 className="text-base font-semibold">Equity</h2>
        {equity.isPending && <p className="text-sm text-muted-foreground">Loading equity curve…</p>}
        {equity.isError && (
          <p role="status" className="text-sm">
            The equity curve could not be loaded.
          </p>
        )}
        {equity.data !== undefined && <EquityChart data={equity.data} />}
      </section>
      {(() => {
        const stats = data.summary as BacktestStatsWithMetrics
        if (stats.overall_metrics != null && stats.performance_averages != null) {
          return (
            <DetailedMetrics
              overall={stats.overall_metrics}
              averages={stats.performance_averages}
            />
          )
        }
        return null
      })()}
      <TradesTable
        runId={data.run_id}
        seriesChoices={p.series ?? ALL_SERIES}
        onOpenStock={(symbol, trade) => {
          setOpenSymbol(symbol)
          setOpenOverlay(
            trade === undefined
              ? null
              : {
                  entryPrice: trade.entry_price,
                  entryDate: trade.entry_date,
                  exitPrice: trade.exit_price,
                  exitDate: trade.exit_date,
                  exitReason: trade.exit_reason,
                  initialStop: trade.initial_stop ?? null,
                  partialExitPrice: trade.partial_exit_price ?? null,
                  partialExitDate: trade.partial_exit_date ?? null,
                },
          )
        }}
        onSymbols={rememberSymbols}
        activeSymbol={openSymbol}
      />
      <HowItWasRun run={data} />
      <StockDrawer
        symbol={openSymbol}
        condition={null}
        symbols={symbols}
        tradeOverlay={openOverlay}
        onSymbolChange={(next) => {
          setOpenSymbol(next)
          setOpenOverlay(null)
        }}
        onClose={() => {
          setOpenSymbol(null)
          setOpenOverlay(null)
        }}
        listName="trades"
      />
    </div>
  )
}
