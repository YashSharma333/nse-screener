// My scans: conditions the user saved in this browser (localStorage), with import and export.
import { useSyncExternalStore } from 'react'
import { isTrueFalse, parseTree, type Node } from '../model/tree'
import { createListStore } from './storage'

/** A saved scan: a named condition kept in this browser. */
export type MyScan = {
  id: string
  name: string
  description: string
  condition: Node
  createdAt: string
  updatedAt: string
  copiedFrom?: string
}

/** What update() may change; the condition is checked again with parseTree. */
export type MyScanPatch = Partial<Pick<MyScan, 'name' | 'description' | 'condition'>>

export type ImportResult =
  { ok: true; scan: MyScan; count: number } | { ok: false; message: string }

export const MAX_NAME = 100
export const MAX_DESCRIPTION = 500
/** Largest import text or file, in characters / bytes. */
export const MAX_FILE = 1_000_000
/** At most this many scans in one backup file. */
export const MAX_BACKUP_SCANS = 500
const DEFAULT_NAME = 'Imported scan'

/** Cuts text to at most `max` UTF-16 units without splitting a surrogate pair. */
function clip(text: string, max: number): string {
  let out = ''
  for (const ch of text) {
    if (out.length + ch.length > max) break
    out += ch
  }
  return out
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function newId(): string {
  return `my-${globalThis.crypto.randomUUID()}`
}

function now(): string {
  return new Date().toISOString()
}

/** Reads one stored entry; null when any field is wrong (the entry is then dropped). */
function readStored(entry: unknown): MyScan | null {
  if (!isRecord(entry)) return null
  const { id, name, description, createdAt, updatedAt, copiedFrom } = entry
  if (typeof id !== 'string' || typeof name !== 'string' || typeof description !== 'string')
    return null
  if (typeof createdAt !== 'string' || typeof updatedAt !== 'string') return null
  if (copiedFrom !== undefined && typeof copiedFrom !== 'string') return null
  const tree = parseTree(entry.condition)
  if (!tree.ok) return null
  const scan: MyScan = { id, name, description, condition: tree.tree, createdAt, updatedAt }
  if (copiedFrom !== undefined) scan.copiedFrom = copiedFrom
  return scan
}

const store = createListStore<MyScan>({
  key: 'nse.myScans.v1',
  field: 'scans',
  what: 'saved scans',
  lockedMessage:
    'Your saved scans are from a different version of this app, so changes are kept only until you close the page.',
  parse: (raw) => {
    const items: MyScan[] = []
    const seen = new Set<string>()
    for (const entry of raw) {
      const scan = readStored(entry)
      // a repeated id would make two cards fight over one key: keep the first, drop the rest
      if (scan !== null && !seen.has(scan.id)) {
        seen.add(scan.id)
        items.push(scan)
      }
    }
    return { items, dropped: raw.length - items.length }
  },
})

interface Draft {
  name: string
  description: string
  condition: Node
}
type DraftResult = ({ ok: true } & Draft) | { ok: false; message: string }

function textField(value: unknown, field: string, max: number): string | { message: string } {
  if (value === undefined || value === null) return ''
  if (typeof value !== 'string') return { message: `The ${field} must be text` }
  if (value.length > max)
    return {
      message: `The ${field} is too long (${String(value.length)} characters; the limit is ${String(max)})`,
    }
  return value
}

/** Turns a strategy file, a backup entry or a bare condition into a checked draft. */
function toDraft(value: unknown): DraftResult {
  if (!isRecord(value)) return { ok: false, message: 'This is not a scan (expected an object)' }
  let raw: unknown
  let name: unknown
  let description: unknown
  if (typeof value.type === 'string') {
    raw = value // a bare condition tree
  } else {
    name = value.name
    description = value.description
    const entry = value.entry
    raw = isRecord(entry) ? entry.condition : value.condition
    if (raw === undefined) return { ok: false, message: 'No condition found in this file' }
  }
  const n = textField(name, 'name', MAX_NAME)
  if (typeof n !== 'string') return { ok: false, message: n.message }
  const d = textField(description, 'description', MAX_DESCRIPTION)
  if (typeof d !== 'string') return { ok: false, message: d.message }
  const tree = parseTree(raw)
  if (!tree.ok) return { ok: false, message: tree.message }
  if (!isTrueFalse(tree.tree))
    return { ok: false, message: 'The top of a scan must be a rule or a group' }
  return {
    ok: true,
    name: n.trim() === '' ? DEFAULT_NAME : n,
    description: d,
    condition: tree.tree,
  }
}

function build(draft: Draft, copiedFrom?: string): MyScan {
  const stamp = now()
  const scan: MyScan = {
    id: newId(),
    name: draft.name,
    description: draft.description,
    condition: draft.condition,
    createdAt: stamp,
    updatedAt: stamp,
  }
  if (copiedFrom !== undefined) scan.copiedFrom = copiedFrom
  return scan
}

/** Saves a new scan and returns it. */
function add(name: string, description: string, condition: Node, copiedFrom?: string): MyScan {
  const scan = build({ name, description, condition }, copiedFrom)
  store.mutate((items) => ({ items: [...items, scan] }))
  return scan
}

/**
 * Changes a scan's name, description or condition and returns it; null (nothing saved, updatedAt
 * untouched) for an unknown id, a name or description over the limit, an invalid condition, or no change.
 */
function update(id: string, patch: MyScanPatch): MyScan | null {
  let result: MyScan | null = null
  store.mutate((items) => {
    const current = items.find((s) => s.id === id)
    if (current === undefined) return null
    if (patch.name !== undefined && patch.name.length > MAX_NAME) return null
    if (patch.description !== undefined && patch.description.length > MAX_DESCRIPTION) return null
    const next: MyScan = { ...current }
    if (patch.name !== undefined) next.name = patch.name
    if (patch.description !== undefined) next.description = patch.description
    if (patch.condition !== undefined) {
      const tree = parseTree(patch.condition)
      if (!tree.ok) return null
      next.condition = tree.tree
    }
    const same =
      next.name === current.name &&
      next.description === current.description &&
      JSON.stringify(next.condition) === JSON.stringify(current.condition)
    if (same) return null
    next.updatedAt = now()
    result = next
    return { items: items.map((s) => (s.id === id ? next : s)) }
  })
  return result
}

/** Deletes a scan. */
function remove(id: string): void {
  store.mutate((items) =>
    items.some((s) => s.id === id) ? { items: items.filter((s) => s.id !== id) } : null,
  )
}

/** Copies a scan as "Copy of <name>" with a new id and returns the copy, or null for an unknown id. */
function duplicate(id: string): MyScan | null {
  const original = store.getSnapshot().items.find((s) => s.id === id)
  if (original === undefined) return null
  const name = clip(`Copy of ${original.name}`, MAX_NAME)
  return add(name, original.description, original.condition, original.id)
}

function strategyShape(scan: Draft) {
  return { name: scan.name, description: scan.description, entry: { condition: scan.condition } }
}

/** Any scan (also a library one) as strategy-file-shaped JSON text, 2-space indent. */
export function strategyJson(scan: Draft): string {
  return JSON.stringify(strategyShape(scan), null, 2)
}

/** One saved scan by id as strategy-file JSON; empty text if unknown. Kept for callers that only have an id. */
function exportOne(id: string): string {
  const scan = store.getSnapshot().items.find((s) => s.id === id)
  return scan === undefined ? '' : strategyJson(scan)
}

/** Every scan as a backup file `{version: 1, scans: [...]}` that importJson reads back. */
function exportAll(): string {
  return JSON.stringify({ version: 1, scans: store.getSnapshot().items }, null, 2)
}

/**
 * Adds scans from a strategy file, a bare condition or a backup `{version: 1, scans}`. A backup
 * adds all its scans (the first is returned) and any bad scan rejects the whole file, all or nothing.
 */
function importJson(text: string): ImportResult {
  if (text.length > MAX_FILE) return { ok: false, message: 'That file is too large for a scan' }
  let parsed: unknown
  try {
    parsed = JSON.parse(text)
  } catch {
    // SyntaxError, or RangeError for absurdly deep JSON
    return { ok: false, message: 'That file is not valid JSON' }
  }
  const drafts: Draft[] = []
  if (isRecord(parsed) && 'scans' in parsed && !('type' in parsed)) {
    if (parsed.version !== 1 || !Array.isArray(parsed.scans))
      return { ok: false, message: 'This backup file is not a version this page can read' }
    if (parsed.scans.length === 0) return { ok: false, message: 'This backup has no scans' }
    if (parsed.scans.length > MAX_BACKUP_SCANS)
      return {
        ok: false,
        message: `This backup has more than ${String(MAX_BACKUP_SCANS)} scans, which is the limit for one file`,
      }
    for (const [i, item] of (parsed.scans as unknown[]).entries()) {
      const draft = toDraft(item)
      if (!draft.ok) {
        const label =
          isRecord(item) && typeof item.name === 'string' ? ` (${clip(item.name, MAX_NAME)})` : ''
        return { ok: false, message: `Scan ${String(i + 1)}${label}: ${draft.message}` }
      }
      drafts.push(draft)
    }
  } else {
    const draft = toDraft(parsed)
    if (!draft.ok) return { ok: false, message: draft.message }
    drafts.push(draft)
  }
  const scans = drafts.map((d) => build(d))
  store.mutate((items) => ({ items: [...items, ...scans] }))
  return { ok: true, scan: scans[0] as MyScan, count: scans.length }
}

/**
 * Writes the list to storage again (after a failed write) and says whether it worked. An empty
 * change still saves, so the unsaved scans in memory reach storage once there is room again.
 */
function retrySave(): boolean {
  store.mutate((items) => ({ items: [...items] }))
  return store.getSnapshot().problem === null
}

/** Test only: forgets the in-memory scans so the next read loads from storage again. */
export function __resetForTests(): void {
  store.reset()
}

/** React hook over the saved scans; shared by every component and every tab. */
export function useMyScans() {
  const snap = useSyncExternalStore(store.subscribe, store.getSnapshot)
  return {
    scans: snap.items,
    problem: snap.problem,
    add,
    update,
    remove,
    duplicate,
    importJson,
    retrySave,
    exportOne,
    exportAll,
  }
}
