// Safe localStorage access and a tiny external store, shared by My scans and the watchlist.

/** Result of reading a stored value: the value (or null) and a plain-English problem if one occurred. */
export interface ReadResult<T> {
  value: T | null
  problem?: string
}

/** Result of a write: ok, or a plain-English problem. */
export interface WriteResult {
  ok: boolean
  problem?: string
}

const SUPPORTED_VERSION = 1

function errorName(error: unknown): string {
  // duck-typed: a DOMException from another realm (or jsdom) is not always an Error instance
  if (typeof error === 'object' && error !== null && 'name' in error) return String(error.name)
  return ''
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

/**
 * Reads and validates a stored `{version: 1, ...}` value; never throws. A missing key is null with
 * no problem; unreadable, unparsable, wrongly versioned (older or newer) or refused values are null
 * with a problem, and the stored text is left untouched (a later save overwrites it).
 */
export function readJson<T>(
  key: string,
  validate: (value: unknown) => T | null,
  what = 'saved scans',
): ReadResult<T> {
  const problem = `Your ${what} could not be read, so the list starts empty. Download a backup next time.`
  let text: string | null
  try {
    text = localStorage.getItem(key)
  } catch (error) {
    // SecurityError when site data is blocked; anything else is just as unreadable
    console.warn(`localStorage read failed (${errorName(error)})`)
    return { value: null, problem }
  }
  if (text === null) return { value: null }
  let parsed: unknown
  try {
    parsed = JSON.parse(text)
  } catch (error) {
    if (!(error instanceof SyntaxError)) throw error
    return { value: null, problem }
  }
  if (!isRecord(parsed) || parsed.version !== SUPPORTED_VERSION) return { value: null, problem }
  const value = validate(parsed)
  return value === null ? { value: null, problem } : { value }
}

/** Writes a value as JSON; never throws, and reports a full or blocked store as a problem. */
export function writeJson(key: string, value: unknown): WriteResult {
  try {
    localStorage.setItem(key, JSON.stringify(value))
    return { ok: true }
  } catch (error) {
    const full = errorName(error) === 'QuotaExceededError'
    return {
      ok: false,
      problem: full
        ? "This browser's storage is full, so your changes are kept only until you close the page."
        : 'This browser is not letting the page save, so your changes are kept only until you close the page.',
    }
  }
}

/** What a store hands to React: the items and any problem to show; replaced only when it changes. */
export interface ListSnapshot<T> {
  items: readonly T[]
  problem: string | null
}

/** What a mutation returns: the new items and an optional problem to report. */
export interface Mutation<T> {
  items: T[]
  problem?: string
}

export interface ListStoreOptions<T> {
  key: string
  /** Name of the array field inside `{version: 1, <field>: [...]}`. */
  field: string
  /** Plain name for messages ("saved scans", "watchlist"). */
  what: string
  /** Turns stored array entries into items, counting entries it dropped. */
  parse: (raw: unknown[]) => { items: T[]; dropped: number }
}

/** A localStorage-backed list store for useSyncExternalStore with a stable snapshot and tab sync. */
export function createListStore<T>(options: ListStoreOptions<T>) {
  const { key, field, what, parse } = options
  let snapshot: ListSnapshot<T> | null = null
  const listeners = new Set<() => void>()

  function load(): ListSnapshot<T> {
    let dropped = 0
    const result = readJson(
      key,
      (stored) => {
        const raw = (stored as Record<string, unknown>)[field]
        if (!Array.isArray(raw)) return null
        const parsed = parse(raw as unknown[])
        dropped = parsed.dropped
        return parsed.items
      },
      what,
    )
    let problem: string | null = result.problem ?? null
    if (result.value !== null && dropped > 0) {
      problem = `${String(dropped)} saved ${dropped === 1 ? 'entry was' : 'entries were'} not valid and ${dropped === 1 ? 'was' : 'were'} skipped.`
    }
    return { items: result.value ?? [], problem }
  }

  function getSnapshot(): ListSnapshot<T> {
    snapshot ??= load()
    return snapshot
  }

  function emit(): void {
    for (const listener of [...listeners]) listener()
  }

  function onStorage(event: StorageEvent): void {
    if (event.key !== null && event.key !== key) return
    snapshot = load()
    emit()
  }

  /** Subscribes to changes (including other tabs); the storage listener lives only while subscribed. */
  function subscribe(listener: () => void): () => void {
    if (listeners.size === 0) window.addEventListener('storage', onStorage)
    listeners.add(listener)
    return () => {
      listeners.delete(listener)
      if (listeners.size === 0) window.removeEventListener('storage', onStorage)
    }
  }

  /**
   * Applies a change to the list and saves it. Returning null means no change. A failed write
   * still updates the in-memory list and sets the problem once. Note: a corrupt or newer stored
   * value stays in place until the first save here, which overwrites it.
   */
  function mutate(change: (items: readonly T[]) => Mutation<T> | null): void {
    const current = getSnapshot()
    const next = change(current.items)
    if (next === null) return
    let problem = next.problem ?? current.problem
    const written = writeJson(key, { version: SUPPORTED_VERSION, [field]: next.items })
    if (!written.ok && written.problem !== undefined) problem = written.problem
    snapshot = { items: next.items, problem }
    emit()
  }

  /** Test only: forgets the in-memory list so the next read loads from storage again. */
  function reset(): void {
    snapshot = null
    emit()
  }

  return { subscribe, getSnapshot, mutate, reset }
}
