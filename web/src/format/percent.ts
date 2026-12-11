export type ChangeTone = 'up' | 'down' | 'flat' | 'none'

/** Signed percent text; the sign (not only colour) carries the direction. */
export function formatChange(n: number | null): { text: string; tone: ChangeTone } {
  if (n === null || !Number.isFinite(n)) return { text: '—', tone: 'none' }
  const rounded = Math.round(n * 100) / 100
  if (rounded === 0) return { text: '0.00%', tone: 'flat' }
  const body = `${Math.abs(rounded).toFixed(2)}%`
  return rounded > 0 ? { text: `+${body}`, tone: 'up' } : { text: `−${body}`, tone: 'down' }
}
