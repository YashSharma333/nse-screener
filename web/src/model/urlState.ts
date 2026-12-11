export interface UrlState {
  series: string[]
  minCap: number | null
  search: string
  sort: string | null
}

const SERIES_CODE = /^[A-Z0-9]{1,4}$/
const SORT = /^[a-z0-9_]{1,40}:(asc|desc)$/
const MAX_SERIES = 20
const MAX_SEARCH = 40

/** Query string ("?a=b") for the screener view; defaults are left out. Never holds the scan id. */
export function encodeState(s: UrlState): string {
  const p = new URLSearchParams()
  if (s.series.length > 0) p.set('series', s.series.join(','))
  if (s.minCap !== null) p.set('minCap', String(s.minCap))
  if (s.search !== '') p.set('search', s.search)
  if (s.sort !== null) p.set('sort', s.sort)
  const text = p.toString()
  return text === '' ? '' : `?${text}`
}

/** Reads a query string back; anything unknown or invalid is ignored. */
export function decodeState(search: string): UrlState {
  const p = new URLSearchParams(search)
  const series = (p.get('series') ?? '')
    .split(',')
    .filter((code) => SERIES_CODE.test(code))
    .slice(0, MAX_SERIES)
  const rawCap = p.get('minCap')
  const cap = rawCap === null || rawCap.trim() === '' ? NaN : Number(rawCap)
  const sort = p.get('sort')
  return {
    series: [...new Set(series)],
    minCap: Number.isFinite(cap) && cap >= 0 ? cap : null,
    search: (p.get('search') ?? '').slice(0, MAX_SEARCH),
    sort: sort !== null && SORT.test(sort) ? sort : null,
  }
}
