import type { ScanRow } from '../api/types'

const FORMULA_START = /^[=+\-@\t\r]/

/** A text cell: stop spreadsheets from running it as a formula, then quote per RFC 4180. */
function textCell(value: string): string {
  const safe = FORMULA_START.test(value) ? `'${value}` : value
  return /[",\r\n]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe
}

/** A number is written plain (a negative number stays a number); null is an empty cell. */
function numberCell(value: number | null | undefined): string {
  return value === null || value === undefined || !Number.isFinite(value) ? '' : String(value)
}

export function toCsv(rows: ScanRow[], valueColumns: string[]): string {
  const lines = [
    ['Symbol', 'Series', 'Close', '% Change', 'Market cap (₹ cr)', ...valueColumns]
      .map(textCell)
      .join(','),
  ]
  for (const r of rows) {
    lines.push(
      [
        textCell(r.symbol),
        textCell(r.series),
        numberCell(r.close),
        numberCell(r.change_1d),
        numberCell(r.market_cap_crore),
        ...valueColumns.map((c) => numberCell(r.values[c])),
      ].join(','),
    )
  }
  return `${lines.join('\r\n')}\r\n`
}
