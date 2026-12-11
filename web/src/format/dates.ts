const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** "2026-12-08" -> "Tue 8 Dec 2026". Pure calendar maths, so no timezone shifts. "—" if invalid. */
export function formatDay(iso: unknown): string {
  if (typeof iso !== 'string' || !/^\d{4}-\d{2}-\d{2}/.test(iso)) return '—'
  const [y = 0, m = 1, d = 1] = iso.slice(0, 10).split('-').map(Number)
  const date = new Date(Date.UTC(y, m - 1, d))
  if (date.getUTCFullYear() !== y || date.getUTCMonth() !== m - 1 || date.getUTCDate() !== d)
    return '—'
  return `${DAYS[date.getUTCDay()] ?? ''} ${String(d)} ${MONTHS[m - 1] ?? ''} ${String(y)}`
}

/** "2026-12-08" -> "8 Dec" (no weekday or year). "—" if invalid. */
export function formatDayShort(iso: unknown): string {
  const full = formatDay(iso)
  if (full === '—') return full
  return full.split(' ').slice(1, 3).join(' ')
}
