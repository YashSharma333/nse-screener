// Safe localStorage access and a tiny external store, shared by My scans and the watchlist.

/** Result of reading a stored value: the value (or null) and a plain-English problem if one occurred. */
export interface ReadResult<T> {
  value: T | null
  problem?: string
  /** Why the value is null: 'version' (stored by another version of the app) or 'unreadable'. */
  kind?: 'version' | 'unreadable'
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
    return { value: null, problem, kind: 'unreadable' }
  }
  if (text === null) return { value: null }
  let parsed: unknown
  try {
    parsed = JSON.parse(text)
  } catch {
    // SyntaxError, or RangeError for absurdly deep JSON: either way the text is unreadable
    return { value: null, problem, kind: 'unreadable' }
  }
  if (!isRecord(parsed)) return { value: null, problem, kind: 'unreadable' }
  if (parsed.version !== SUPPORTED_VERSION) return { value: null, problem, kind: 'version' }
  let value: T | null
  try {
    value = validate(parsed)
  } catch {
    return { value: null, problem, kind: 'unreadable' }
  }
  return value === null ? { value: null, problem, kind: 'unreadable' } : { value }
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
  /** Shown instead of saving when the stored value comes from another version of the app. */
  lockedMessage: string
  /** Turns stored array entries into items, counting entries it dropped. */
  parse: (raw: unknown[]) => { items: T[]; dropped: number }
}

/** A localStorage-backed list store for useSyncExternalStore with a stable snapshot and tab sync. */
export function createListStore<T>(options: ListStoreOptions<T>) {
  const { key, field, what, parse, lockedMessage } = options
  let snapshot: ListSnapshot<T> | null = null
  // true while the stored value belongs to another version of the app: never overwrite it
  let locked = false
  // true after a failed write: the in-memory list is ahead of storage and must not be dropped
  let unsaved = false
  // the stored text we last read or wrote, to notice another tab's change before saving
  let lastText: string | null = null
  // stored text that the next save would overwrite although part of it was unreadable
  let backupText: string | null = null
  const listeners = new Set<() => void>()

  function rawText(): string | null {
    try {
      return localStorage.getItem(key)
    } catch {
      return null
    }
  }

  /** Best effort: keeps the first copy of damaged text under `<key>.broken`; never throws. */
  function keepBackup(): void {
    if (backupText === null) return
    const text = backupText
    backupText = null
    try {
      if (localStorage.getItem(`${key}.broken`) === null)
        localStorage.setItem(`${key}.broken`, text)
    } catch {
      // full or blocked: the normal save must still go ahead
    }
  }

  function load(): ListSnapshot<T> {
    lastText = rawText()
    unsaved = false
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
    locked = result.kind === 'version'
    let problem: string | null = result.problem ?? null
    if (result.value !== null && dropped > 0) {
      problem = `${String(dropped)} saved ${dropped === 1 ? 'entry was' : 'entries were'} not valid and ${dropped === 1 ? 'was' : 'were'} skipped.`
    }
    const damaged = result.kind === 'unreadable' || (result.value !== null && dropped > 0)
    backupText = damaged ? lastText : null
    if (backupText !== null && problem !== null) {
      problem += ' A copy of the unreadable data is kept in this browser when you next save.'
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
    try {
      if (event.storageArea !== window.localStorage) return
    } catch {
      return // SecurityError: site data is blocked
    }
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
      if (listeners.size === 0) {
        window.removeEventListener('storage', onStorage)
        // another tab may change the list while nobody listens: read again next time, unless the
        // in-memory list holds changes that were never saved (failed write or version lock)
        if (!unsaved && !locked) snapshot = null
      }
    }
  }

  /**
   * Applies a change to the list and saves it. Returning null means no change. The list is first
   * re-read when another tab changed the stored text. A failed write still updates the in-memory
   * list and sets the problem (the same text is not announced again); a good write clears it. A
   * stored value from another version is never overwritten (memory only); a corrupt value is
   * overwritten by the first save here.
   */
  function mutate(change: (items: readonly T[]) => Mutation<T> | null): void {
    if (snapshot !== null && rawText() !== lastText) {
      snapshot = load()
      emit()
    }
    const current = getSnapshot()
    const next = change(current.items)
    if (next === null) return
    let problem: string | null
    if (locked) {
      problem = lockedMessage
    } else {
      keepBackup()
      const written = writeJson(key, { version: SUPPORTED_VERSION, [field]: next.items })
      unsaved = !written.ok
      if (written.ok) {
        lastText = rawText()
        problem = next.problem ?? null
      } else {
        problem = written.problem ?? next.problem ?? null
      }
    }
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
