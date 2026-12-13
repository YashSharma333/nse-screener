import type { ScanResponse } from '@/api/types'
import { formatRupees } from '@/format/money'

export interface Blocker {
  path: string
  text: string
  series: string
  passing: number
  scanned: number
}

export interface ZeroExplanation {
  headline: string
  blockers: Blocker[]
}

export interface ExplainZeroArgs {
  partCounts: ScanResponse['part_counts']
  seriesStocks: Record<string, number>
  selectedSeries: string[]
  lines: Array<{ path: string; text: string; on: boolean }>
  matchesInSelection: number
  /**
   * True for paths that are compare parts. Default: every line counts as a compare
   * (the lines come from the API, which lists only true/false parts). The Screener
   * passes the real predicate built from trueFalsePaths.
   */
  isCompare?: (path: string) => boolean
}

function joinSeries(items: string[], word: 'or' | 'and'): string {
  const last = items.at(-1)
  if (items.length <= 1 || last === undefined) return items.join('')
  return `${items.slice(0, -1).join(', ')} ${word} ${last}`
}

/** Why a scan found nothing in the selected series: the rule that removed them. */
export function explainZero(args: ExplainZeroArgs): ZeroExplanation | null {
  if (args.matchesInSelection > 0) return null
  const { partCounts, seriesStocks, selectedSeries, lines } = args
  const isCompare = args.isCompare ?? (() => true)
  const scannedOf = (s: string) => seriesStocks[s] ?? 0

  if (selectedSeries.length === 0) return { headline: 'No series selected.', blockers: [] }
  if (selectedSeries.every((s) => scannedOf(s) === 0)) {
    return { headline: 'No stocks of the selected series traded on this day.', blockers: [] }
  }

  // Only on:true lines: the API already reports a line under a switched-off parent as off.
  const candidates = lines.filter((l) => l.on && isCompare(l.path))
  const blockers: Blocker[] = []
  for (const series of selectedSeries) {
    const scanned = scannedOf(series)
    if (scanned === 0) continue
    let best: Blocker | undefined
    for (const line of candidates) {
      const passing = partCounts[line.path]?.[series] ?? 0
      if (best === undefined || passing < best.passing) {
        best = { path: line.path, text: line.text, series, passing, scanned }
        if (passing === 0) break
      }
    }
    if (best) blockers.push(best)
  }

  const names = joinSeries(selectedSeries, 'or')
  let headline = `No ${names} stocks match.`
  const paths = [...new Set(blockers.map((b) => b.path))]
  for (const path of paths) {
    const group = blockers.filter((b) => b.path === path)
    const text = group[0]?.text ?? ''
    const passed = group.map(
      (b) => `${formatRupees(b.passing)} of ${formatRupees(b.scanned)} ${b.series} stocks`,
    )
    headline += ` "${text}" is passed by ${joinSeries(passed, 'and')}. Switch that rule off to include them.`
  }
  if (blockers.length === 0) {
    const scanned = selectedSeries.map((s) => `${formatRupees(scannedOf(s))} ${s} stocks`)
    headline += ` ${joinSeries(scanned, 'and')} were scanned.`
  }
  return { headline, blockers }
}
