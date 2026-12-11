// Undo history as an immutable value, so it fits a reducer: every call returns a new history.

export interface History<T> {
  readonly present: T
  readonly canUndo: boolean
  readonly canRedo: boolean
  /** Makes `state` the present and drops the redo branch; the same state again changes nothing. */
  push(state: T): History<T>
  /** Steps back one state (the same history when there is nothing to undo). */
  undo(): History<T>
  /** Steps forward one state (the same history when there is nothing to redo). */
  redo(): History<T>
}

/** Starts a history keeping at most `limit` undo steps (the oldest are dropped first). */
export function createHistory<T>(initial: T, limit = 100): History<T> {
  return build([], initial, [], Math.max(1, Math.floor(limit) || 1))
}

/** Builds a history value from its past, present and future. */
function build<T>(past: readonly T[], present: T, future: readonly T[], limit: number): History<T> {
  const self: History<T> = {
    present,
    canUndo: past.length > 0,
    canRedo: future.length > 0,
    push(state) {
      if (Object.is(state, present)) return self
      return build([...past, present].slice(-limit), state, [], limit)
    },
    undo() {
      const previous = past[past.length - 1]
      if (previous === undefined && past.length === 0) return self
      return build(past.slice(0, -1), previous as T, [present, ...future], limit)
    },
    redo() {
      if (future.length === 0) return self
      return build([...past, present], future[0] as T, future.slice(1), limit)
    },
  }
  return self
}
