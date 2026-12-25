import { useState } from 'react'
import { Link } from 'react-router-dom'
import { apiPost } from '@/api/client'
import { ApiError } from '@/api/errors'
import type {
  PairBandPoint,
  PairTradingPair,
  PairTradingRequest,
  PairTradingResponse,
} from '@/api/types'
import { Button } from '@/components/ui/button'
import { formatDay } from '@/format/dates'
import { cn } from '@/lib/utils'

function BandChart({
  pair,
  points,
}: {
  pair: { symbol_a: string; symbol_b: string }
  points: PairBandPoint[]
}) {
  if (points.length < 2) return null
  const width = 640
  const height = 180
  const pad = 16
  const values = points.flatMap((p) => [p.ratio, p.upper_2sd, p.lower_2sd])
  const minY = Math.min(...values)
  const maxY = Math.max(...values)
  const spanY = maxY - minY || 1
  const x = (i: number) => pad + (i / (points.length - 1)) * (width - pad * 2)
  const y = (v: number) => height - pad - ((v - minY) / spanY) * (height - pad * 2)
  const pathOf = (fn: (p: PairBandPoint) => number) =>
    points.map((p, i) => `${i === 0 ? 'M' : 'L'}${x(i).toFixed(1)},${y(fn(p)).toFixed(1)}`).join(' ')

  const first = points[0]?.date ?? ''
  const last = points[points.length - 1]?.date ?? ''

  return (
    <section
      aria-label={`Ratio band chart for ${pair.symbol_a} / ${pair.symbol_b}`}
      className="grid gap-2 rounded-lg border bg-card p-3"
    >
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <h2 className="font-semibold">
          {pair.symbol_a} / {pair.symbol_b} Ratio &amp; ±2 SD Bands
        </h2>
        <span className="text-xs text-muted-foreground">
          {first && last ? `${formatDay(first)} to ${formatDay(last)}` : ''}
        </span>
      </div>
      <svg
        viewBox={`0 0 ${String(width)} ${String(height)}`}
        className="h-44 w-full"
        role="img"
        aria-label={`${pair.symbol_a} divided by ${pair.symbol_b} ratio with mean and 2 SD bands`}
      >
        <path
          d={pathOf((p) => p.upper_2sd)}
          fill="none"
          stroke="currentColor"
          strokeOpacity={0.35}
          strokeDasharray="4 4"
        />
        <path
          d={pathOf((p) => p.lower_2sd)}
          fill="none"
          stroke="currentColor"
          strokeOpacity={0.35}
          strokeDasharray="4 4"
        />
        <path
          d={pathOf((p) => p.mean)}
          fill="none"
          stroke="currentColor"
          strokeOpacity={0.5}
          strokeWidth={1.25}
        />
        <path d={pathOf((p) => p.ratio)} fill="none" stroke="#10b981" strokeWidth={2} />
      </svg>
    </section>
  )
}

function fmt(n: number | null | undefined, digits = 2): string {
  if (n === null || n === undefined || !Number.isFinite(n)) return '—'
  return n.toFixed(digits)
}

export default function Pairs() {
  const [lookback, setLookback] = useState('120')
  const [universe, setUniverse] = useState('100')
  const [minAbsZ, setMinAbsZ] = useState('1.5')
  const [minCorr, setMinCorr] = useState('0.5')
  const [symbolA, setSymbolA] = useState('')
  const [symbolB, setSymbolB] = useState('')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [result, setResult] = useState<PairTradingResponse | null>(null)
  const [selected, setSelected] = useState<PairTradingPair | null>(null)
  const [bandPoints, setBandPoints] = useState<PairBandPoint[] | null>(null)

  async function runScan(overridePair?: { symbol_a: string; symbol_b: string }) {
    setError(null)
    const a = (overridePair?.symbol_a ?? symbolA).trim().toUpperCase()
    const b = (overridePair?.symbol_b ?? symbolB).trim().toUpperCase()
    if ((a === '') !== (b === '')) {
      setError('Enter both Symbol A and Symbol B, or leave both empty to scan the universe.')
      return
    }
    const body: PairTradingRequest = {
      lookback_days: Number(lookback),
      universe_size: Number(universe),
      min_abs_z: Number(minAbsZ),
      min_correlation: Number(minCorr),
      ...(a !== '' && b !== '' ? { symbol_a: a, symbol_b: b } : {}),
    }
    setLoading(true)
    try {
      const res = await apiPost<PairTradingResponse>('/api/pair-trading', body)
      if (overridePair) {
        setBandPoints(res.band_series ?? null)
      } else {
        setResult(res)
        setSelected(res.pairs[0] ?? null)
        setBandPoints(res.band_series ?? null)
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.detail : 'Could not scan pairs.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="grid gap-4">
      <div className="grid gap-1">
        <h1 className="text-xl font-semibold">Pair Trading</h1>
        <p className="text-sm text-muted-foreground">
          Statistical mean-reversion scan over the most liquid EQ stocks (read-only).
        </p>
      </div>

      <section aria-label="Pair scan parameters" className="grid gap-3 rounded-lg border bg-card p-4 text-sm">
        <div className="grid gap-2 sm:grid-cols-3 lg:grid-cols-6">
          <label className="grid gap-1">
            <span>Lookback days</span>
            <input
              type="number"
              className="rounded border bg-background px-2 py-1.5"
              value={lookback}
              onChange={(e) => {
                setLookback(e.target.value)
              }}
            />
          </label>
          <label className="grid gap-1">
            <span>Universe size</span>
            <input
              type="number"
              className="rounded border bg-background px-2 py-1.5"
              value={universe}
              onChange={(e) => {
                setUniverse(e.target.value)
              }}
            />
          </label>
          <label className="grid gap-1">
            <span>Min |Z-Score|</span>
            <input
              type="number"
              step="0.1"
              className="rounded border bg-background px-2 py-1.5"
              value={minAbsZ}
              onChange={(e) => {
                setMinAbsZ(e.target.value)
              }}
            />
          </label>
          <label className="grid gap-1">
            <span>Min correlation</span>
            <input
              type="number"
              step="0.05"
              className="rounded border bg-background px-2 py-1.5"
              value={minCorr}
              onChange={(e) => {
                setMinCorr(e.target.value)
              }}
            />
          </label>
          <label className="grid gap-1">
            <span>Symbol A (optional)</span>
            <input
              placeholder="e.g. HDFCBANK"
              className="rounded border bg-background px-2 py-1.5 uppercase"
              value={symbolA}
              onChange={(e) => {
                setSymbolA(e.target.value)
              }}
            />
          </label>
          <label className="grid gap-1">
            <span>Symbol B (optional)</span>
            <input
              placeholder="e.g. ICICIBANK"
              className="rounded border bg-background px-2 py-1.5 uppercase"
              value={symbolB}
              onChange={(e) => {
                setSymbolB(e.target.value)
              }}
            />
          </label>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            type="button"
            size="sm"
            disabled={loading}
            onClick={() => {
              void runScan()
            }}
          >
            {loading ? 'Scanning…' : 'Scan Pairs'}
          </Button>
          {result?.as_of != null && (
            <span className="text-xs text-muted-foreground">
              As of {formatDay(result.as_of)} · {String(result.universe_size)} liquid stocks
            </span>
          )}
        </div>
        {error !== null && (
          <p role="alert" className="text-xs text-red-700 dark:text-red-400">
            {error}
          </p>
        )}
      </section>

      {selected !== null && bandPoints !== null && bandPoints.length > 1 && (
        <BandChart pair={selected} points={bandPoints} />
      )}

      {result !== null && result.pairs.length === 0 && (
        <p className="text-sm text-muted-foreground">
          No pairs matched those filters. Try lowering Min |Z-Score| or Min correlation.
        </p>
      )}

      {result !== null && result.pairs.length > 0 && (
        <div className="overflow-x-auto rounded-lg border">
          <table className="w-full text-left text-sm">
            <thead className="border-b bg-muted/50 text-xs text-muted-foreground">
              <tr>
                <th className="px-3 py-2 font-medium">Pair</th>
                <th className="px-3 py-2 text-right font-medium">Ratio</th>
                <th className="px-3 py-2 text-right font-medium">Mean</th>
                <th className="px-3 py-2 text-right font-medium">SD</th>
                <th className="px-3 py-2 text-right font-medium">Z-Score</th>
                <th className="px-3 py-2 text-right font-medium">Corr</th>
                <th className="px-3 py-2 text-right font-medium">Beta</th>
                <th className="px-3 py-2 text-right font-medium">Half-life</th>
                <th className="px-3 py-2 text-right font-medium">ADF</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {result.pairs.map((p) => {
                const key = `${p.symbol_a}:${p.symbol_b}`
                const active =
                  selected?.symbol_a === p.symbol_a && selected.symbol_b === p.symbol_b
                const extreme = Math.abs(p.z_score) >= 2
                return (
                  <tr key={key} className={cn(active && 'bg-accent/50')}>
                    <td className="px-3 py-2 font-medium">
                      <button
                        type="button"
                        className="hover:underline"
                        onClick={() => {
                          setSelected(p)
                          void runScan({ symbol_a: p.symbol_a, symbol_b: p.symbol_b })
                        }}
                      >
                        {p.symbol_a} / {p.symbol_b}
                      </button>{' '}
                      <span className="text-xs text-muted-foreground">
                        (
                        <Link
                          to={`/stock/${encodeURIComponent(p.symbol_a)}`}
                          className="hover:underline"
                        >
                          {p.symbol_a}
                        </Link>
                        )
                      </span>
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums">{fmt(p.ratio, 3)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{fmt(p.mean, 3)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{fmt(p.sd, 3)}</td>
                    <td
                      className={cn(
                        'px-3 py-2 text-right font-medium tabular-nums',
                        extreme &&
                          (p.z_score > 0
                            ? 'text-red-700 dark:text-red-400'
                            : 'text-emerald-700 dark:text-emerald-400'),
                      )}
                    >
                      {fmt(p.z_score)}
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums">
                      {fmt(p.return_correlation)}
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums">{fmt(p.hedge_ratio)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{fmt(p.half_life, 1)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{fmt(p.adf_score)}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
