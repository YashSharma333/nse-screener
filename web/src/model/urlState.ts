export interface SortSpec {
  id: string
  desc: boolean
}

function validSortId(id: string): boolean {
  if (id.length === 0 || id.length > MAX_SORT_ID || CONTROL.test(id)) return false
  return BUILTIN_SORT_IDS.has(id) || (id.startsWith('v:') && id.length > 2)
}

/** "v:RSI 14:desc" -> {id: "v:RSI 14", desc: true}; null when the id or direction is not valid. */
export function parseSort(sort: string | null): SortSpec | null {
  if (sort === null) return null
  const at = sort.lastIndexOf(':')
  if (at < 0) return null
  const dir = sort.slice(at + 1)
  const id = sort.slice(0, at)
  if ((dir !== 'asc' && dir !== 'desc') || !validSortId(id)) return null
  return { id, desc: dir === 'desc' }
}

export function formatSort(sort: SortSpec | null): string | null {
  return sort === null ? null : `${sort.id}:${sort.desc ? 'desc' : 'asc'}`
}

function safeDecode(text: string): string {
  try {
    return decodeURIComponent(text)
  } catch {
    return text
  }
}

export interface UrlState {
  series: string[]
  minCap: number | null
  search: string
  sort: string | null
}

const SERIES_CODE = /^[A-Z0-9]{1,4}$/
/** Sort ids of the built-in columns; every value column is `v:<name>`. */
const BUILTIN_SORT_IDS = new Set(['symbol', 'series', 'close', 'change_1d', 'market_cap'])
const MAX_SORT_ID = 80
// eslint-disable-next-line no-control-regex
const CONTROL = /[\u0000-\u001f\u007f]/
const MAX_SERIES = 20
const MAX_SEARCH = 40

/** Query string ("?a=b") for the screener view; defaults are left out. Never holds the scan id. */
export function encodeState(s: UrlState): string {
  const p = new URLSearchParams()
  if (s.series.length > 0) p.set('series', s.series.join(','))
  if (s.minCap !== null) p.set('minCap', String(s.minCap))
  if (s.search !== '') p.set('search', s.search)
  const sort = parseSort(s.sort)
  if (sort !== null) p.set('sort', `${encodeURIComponent(sort.id)}:${sort.desc ? 'desc' : 'asc'}`)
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
  const rawSort = p.get('sort')
  const at = rawSort === null ? -1 : rawSort.lastIndexOf(':')
  const sort =
    rawSort === null || at < 0
      ? null
      : formatSort(parseSort(`${safeDecode(rawSort.slice(0, at))}${rawSort.slice(at)}`))
  return {
    series: [...new Set(series)],
    minCap: Number.isFinite(cap) && cap >= 0 ? cap : null,
    search: (p.get('search') ?? '').slice(0, MAX_SEARCH),
    sort,
  }
}
