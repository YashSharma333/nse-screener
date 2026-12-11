import type { ScanRow } from '../api/types'

export interface UniverseFilter {
  series: string[]
  minMarketCapCrore: number | null
}

export interface SeriesCount {
  series: string
  matches: number
  scanned: number
}

/** Keep rows of the chosen series (none chosen = no rows) at or above the minimum cap. */
export function filterRows(rows: ScanRow[], f: UniverseFilter): ScanRow[] {
  const chosen = new Set(f.series)
  const min = f.minMarketCapCrore
  return rows.filter((r) => {
    if (!chosen.has(r.series)) return false
    if (min === null) return true
    return r.market_cap_crore !== null && r.market_cap_crore >= min
  })
}

/** Per series: rows given (matches) against stocks scanned; biggest universe first. */
export function seriesCounts(rows: ScanRow[], seriesStocks: Record<string, number>): SeriesCount[] {
  const matches = new Map<string, number>()
  for (const r of rows) matches.set(r.series, (matches.get(r.series) ?? 0) + 1)
  return Object.entries(seriesStocks)
    .map(([series, scanned]) => ({ series, matches: matches.get(series) ?? 0, scanned }))
    .sort((a, b) => b.scanned - a.scanned || a.series.localeCompare(b.series))
}
