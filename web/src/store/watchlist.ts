// The watchlist: stock symbols the user follows, kept in localStorage and synced to the server when signed in.
import { useSyncExternalStore } from 'react'
import { createListStore } from './storage'

/** At most this many symbols in the watchlist. */
export const MAX_WATCHLIST = 200
const FULL_MESSAGE = `The watchlist is full (${String(MAX_WATCHLIST)}).`

function normalize(symbol: string): string {
  return symbol.trim().toUpperCase()
}

export interface WatchlistSyncHandlers {
  add: (symbol: string) => void
  remove: (symbol: string) => void
  clear: (removed: string[]) => void
}

let syncHandlers: WatchlistSyncHandlers | null = null
let syncListeners = new Set<() => void>()
let syncedFlag = false

function notifySync(): void {
  for (const listener of syncListeners) listener()
}

function subscribeSync(listener: () => void): () => void {
  syncListeners.add(listener)
  return () => {
    syncListeners.delete(listener)
  }
}

function getSyncedSnapshot(): boolean {
  return syncedFlag
}

/** Registers or clears server-sync callbacks (called by `<WatchlistSync />` based on auth state). */
export function setWatchlistSync(handlers: WatchlistSyncHandlers | null): void {
  syncHandlers = handlers
  const next = handlers !== null
  if (next !== syncedFlag) {
    syncedFlag = next
    notifySync()
  }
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

/** Replaces the local list with normalized symbols from the server (does not echo back to sync handlers). */
export function replaceWatchlist(symbols: string[]): void {
  const seen = new Set<string>()
  for (const entry of symbols) {
    const s = normalize(entry)
    if (s !== '') seen.add(s)
  }
  const next = [...seen].slice(0, MAX_WATCHLIST)
  store.mutate(() => ({ items: next }))
}

/** Reads the current watchlist symbols synchronously (used for initial merge on sign-in). */
export function getWatchlistSymbols(): readonly string[] {
  return store.getSnapshot().items
}

/** Toggles a symbol: removes it if present, else appends it (ignored with a message when full). */
function toggle(symbol: string): void {
  const s = normalize(symbol)
  if (s === '') return
  const outcome: { action: 'add' | 'remove' | null } = { action: null }
  store.mutate((items) => {
    if (items.includes(s)) {
      outcome.action = 'remove'
      return { items: items.filter((x) => x !== s) }
    }
    if (items.length >= MAX_WATCHLIST) return { items: [...items], problem: FULL_MESSAGE }
    outcome.action = 'add'
    return { items: [...items, s] }
  })
  if (outcome.action === 'add') syncHandlers?.add(s)
  if (outcome.action === 'remove') syncHandlers?.remove(s)
}

/** Takes a symbol out (does nothing when it is not there; unlike toggle, never adds). */
function remove(symbol: string): void {
  const s = normalize(symbol)
  const outcome = { removed: false }
  store.mutate((items) => {
    if (!items.includes(s)) return null
    outcome.removed = true
    return { items: items.filter((x) => x !== s) }
  })
  if (outcome.removed) syncHandlers?.remove(s)
}

/** Empties the watchlist. */
function clear(): void {
  const outcome: { removed: string[] } = { removed: [] }
  store.mutate((items) => {
    if (items.length === 0) return null
    outcome.removed = [...items]
    return { items: [] }
  })
  if (outcome.removed.length > 0) syncHandlers?.clear(outcome.removed)
}

/** Test only: forgets the in-memory watchlist and sync handlers so the next read loads fresh. */
export function __resetForTests(): void {
  store.reset()
  syncHandlers = null
  syncedFlag = false
  syncListeners = new Set()
}

/** React hook over the watchlist store; the list is shared by every component and every tab. */
export function useWatchlist() {
  const snap = useSyncExternalStore(store.subscribe, store.getSnapshot)
  const synced = useSyncExternalStore(subscribeSync, getSyncedSnapshot)
  return {
    symbols: snap.items,
    problem: snap.problem,
    synced,
    has: (symbol: string) => snap.items.includes(normalize(symbol)),
    toggle,
    remove,
    clear,
  }
}
