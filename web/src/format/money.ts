const DASH = '—'
const MINUS = '−'

/** Indian digit grouping (last three, then pairs) for a whole number. */
function groupIndian(whole: number): string {
  const digits = String(Math.abs(Math.round(whole)))
  if (digits.length <= 3) return digits
  const tail = digits.slice(-3)
  const head = digits.slice(0, -3).replace(/\B(?=(\d{2})+(?!\d))/g, ',')
  return `${head},${tail}`
}

export function formatRupees(n: number | null): string {
  if (n === null || !Number.isFinite(n)) return DASH
  const text = groupIndian(n)
  return n < 0 && text !== '0' ? `${MINUS}${text}` : text
}

/** A share price: rupee sign, Indian grouping, two decimals (the day's close, 52-week high). */
export function formatPrice(n: number | null): string {
  if (n === null || !Number.isFinite(n)) return DASH
  return `₹${n.toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`
}

/** A plain number with Indian grouping and at most two decimals (RSI, rule values). */
export function formatPlainNumber(n: number | null): string {
  if (n === null || !Number.isFinite(n)) return DASH
  return n.toLocaleString('en-IN', { maximumFractionDigits: 2 })
}

/** Market cap is already stored in crore. */
export function formatCrore(n: number | null): string {
  if (n === null || !Number.isFinite(n)) return DASH
  return `₹${formatRupees(n)} cr`
}

const LAKH = 100_000
const CRORE = 10_000_000

/** Share volume: lakh and crore above 1 lakh, plain grouped number below. */
export function formatVolume(n: number | null): string {
  if (n === null || !Number.isFinite(n)) return DASH
  // Round first, then pick the unit, so 99.96 lakh becomes 1.0 Cr and not 100.0 L.
  const lakh = Math.round((n / LAKH) * 10) / 10
  if (n >= CRORE || lakh >= 100) return `${(n / CRORE).toFixed(1)} Cr`
  if (n >= LAKH) return `${lakh.toFixed(1)} L`
  return formatRupees(n)
}
