import type { StockResponse } from '@/api/types'
import { formatCrore, formatVolume } from '@/format/money'

function num(n: number | null): string {
  return n === null || !Number.isFinite(n)
    ? '—'
    : n.toLocaleString('en-IN', { maximumFractionDigits: 2 })
}

/** Key facts as the API computed them. */
export function Facts({ facts }: { facts: StockResponse['facts'] }) {
  const rows: Array<[string, string]> = [
    ['52-week high', num(facts.high_52w)],
    ['52-week low', num(facts.low_52w)],
    ['Market cap', formatCrore(facts.market_cap_crore)],
    ['20-day average volume', formatVolume(facts.avg_volume_20)],
    ['RSI 14', num(facts.rsi_14)],
  ]
  return (
    <section aria-labelledby="key-facts" className="grid gap-2">
      <h3 id="key-facts" className="text-sm font-medium">
        Key facts
      </h3>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-1 text-sm">
        {rows.map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-muted-foreground">{label}</dt>
            <dd className="text-right tabular-nums">{value}</dd>
          </div>
        ))}
      </dl>
    </section>
  )
}
