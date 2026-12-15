// The watchlist: stock symbols the user follows, kept in this browser (localStorage).
import { useSyncExternalStore } from 'react'
import { createListStore } from './storage'

/** At most this many symbols in the watchlist. */
export const MAX_WATCHLIST = 200
const FULL_MESSAGE = `The watchlist is full (${String(MAX_WATCHLIST)}).`

function normalize(symbol: string): string {
  return symbol.trim().toUpperCase()
}

const store = createListStore<string>({
  key: 'nse.watchlist.v1',
  field: 'symbols',
  what: 'watchlist',
  lockedMessage:
    'Your watchlist is from a different version of this app, so changes are kept only until you close the page.',
  parse: (raw) => {
    const seen = new Set<string>()
    for (const entry of raw) {
      const symbol = typeof entry === 'string' ? normalize(entry) : ''
      if (symbol !== '') seen.add(symbol)
    }
    // duplicates and junk are cleaned silently: a symbol is easy to add again, so no message
    return { items: [...seen].slice(0, MAX_WATCHLIST), dropped: 0 }
  },
})

/** Toggles a symbol: removes it if present, else appends it (ignored with a message when full). */
function toggle(symbol: string): void {
  const s = normalize(symbol)
  if (s === '') return
  store.mutate((items) => {
    if (items.includes(s)) return { items: items.filter((x) => x !== s) }
    if (items.length >= MAX_WATCHLIST) return { items: [...items], problem: FULL_MESSAGE }
    return { items: [...items, s] }
  })
}

/** Takes a symbol out (does nothing when it is not there; unlike toggle, never adds). */
function remove(symbol: string): void {
  const s = normalize(symbol)
  store.mutate((items) => (items.includes(s) ? { items: items.filter((x) => x !== s) } : null))
}

/** Empties the watchlist. */
function clear(): void {
  store.mutate((items) => (items.length === 0 ? null : { items: [] }))
}

/** Test only: forgets the in-memory watchlist so the next read loads from storage again. */
export function __resetForTests(): void {
  store.reset()
}

/** React hook over the watchlist store; the list is shared by every component and every tab. */
export function useWatchlist() {
  const snap = useSyncExternalStore(store.subscribe, store.getSnapshot)
  return {
    symbols: snap.items,
    problem: snap.problem,
    has: (symbol: string) => snap.items.includes(normalize(symbol)),
    toggle,
    remove,
    clear,
  }
}
