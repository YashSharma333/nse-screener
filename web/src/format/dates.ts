const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat']
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

/** "2026-12-08" -> "Mon 8 Dec 2026". Pure calendar maths, so no timezone shifts. */
export function formatDay(iso: string): string {
  const [y = 0, m = 1, d = 1] = iso.slice(0, 10).split('-').map(Number)
  const date = new Date(Date.UTC(y, m - 1, d))
  return `${DAYS[date.getUTCDay()] ?? ''} ${String(d)} ${MONTHS[m - 1] ?? ''} ${String(y)}`
}
