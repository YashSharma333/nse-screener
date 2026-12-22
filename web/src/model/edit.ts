// Pure edits of a condition tree: each returns a NEW tree (unchanged parts are shared, the input is
// never mutated) and returns the input itself when the request is not allowed.
import { getAt, parsePath, type Path } from './paths'
import {
  isTrueFalse,
  MAX_TEXT,
  type CompareNode,
  type GroupMode,
  type GroupNode,
  type Node,
} from './tree'

type TrueFalse = CompareNode | GroupNode

/** The backend's field order per type, so a key added later lands where the backend would dump it. */
const KEY_ORDER: Record<string, string[]> = {
  compare: ['type', 'op', 'left', 'right', 'enabled', 'note'],
  group: ['type', 'mode', 'children', 'enabled', 'label', 'note', 'negate'],
}

/** Copy of a node with one key set (or deleted when value is undefined), keeping the key order stable. */
function withKey<N extends TrueFalse>(
  node: N,
  key: 'enabled' | 'note' | 'label' | 'negate',
  value: unknown,
): N {
  const order = KEY_ORDER[node.type] ?? []
  const entries = Object.entries(node)
  const at = entries.findIndex(([k]) => k === key)
  if (at < 0 && value === undefined) return node
  if (at >= 0 && entries[at]?.[1] === value) return node
  if (at >= 0) {
    if (value === undefined) entries.splice(at, 1)
    else entries[at] = [key, value]
  } else if (value !== undefined) {
    const rank = order.indexOf(key)
    const before = entries.findIndex(([k]) => order.indexOf(k) > rank)
    entries.splice(before < 0 ? entries.length : before, 0, [key, value])
  }
  return Object.fromEntries(entries) as N
}

/** Rebuilds the tree with the node at `steps` replaced by `fn(node)`; shares everything else. */
function mapAt(node: Node, steps: number[], fn: (n: Node) => Node, depth = 0): Node {
  if (depth === steps.length) return fn(node)
  if (node.type !== 'group') return node
  const index = steps[depth] as number
  const child = node.children[index]
  if (child === undefined) return node
  const children = node.children.slice()
  children[index] = mapAt(child, steps, fn, depth + 1)
  return { ...node, children }
}

/** Applies `fn` to the true/false node at a path; returns the input when the path or the node is wrong. */
function editNode(root: Node, path: Path, fn: (n: TrueFalse) => TrueFalse): Node {
  const steps = parsePath(path)
  const node = getAt(root, path)
  if (steps === null || node === undefined || !isTrueFalse(node)) return root
  const next = fn(node)
  if (next === node) return root // nothing changed: same reference, so no undo step
  return mapAt(root, steps, () => next)
}

/** Switches a part on or off; "on" deletes the key so an untouched tree dumps like the backend's. */
export function setEnabled(root: Node, path: Path, enabled: boolean): Node {
  return editNode(root, path, (n) => withKey(n, 'enabled', enabled ? undefined : false))
}

/** Sets a note (null or empty removes it); refused when longer than 200 characters. */
export function setNote(root: Node, path: Path, note: string | null): Node {
  if (note !== null && note.length > MAX_TEXT) return root
  return editNode(root, path, (n) =>
    withKey(n, 'note', note === null || note === '' ? undefined : note),
  )
}

/** Sets a group's label (null or empty removes it); groups only, at most 200 characters. */
export function setLabel(root: Node, path: Path, label: string | null): Node {
  if (label !== null && label.length > MAX_TEXT) return root
  if (getAt(root, path)?.type !== 'group') return root
  return editNode(root, path, (n) =>
    withKey(n, 'label', label === null || label === '' ? undefined : label),
  )
}

/** Changes how a group combines its children (all, any_1..any_5, legacy any); groups only. */
export function setGroupMode(root: Node, path: Path, mode: GroupMode): Node {
  if (getAt(root, path)?.type !== 'group') return root
  return editNode(root, path, (n) => (n.type === 'group' && n.mode !== mode ? { ...n, mode } : n))
}

/** Sets a group's pass/fail polarity (`true` = fails, `false` removes the key = passes). */
export function setGroupNegate(root: Node, path: Path, negate: boolean): Node {
  if (getAt(root, path)?.type !== 'group') return root
  return editNode(root, path, (n) => withKey(n, 'negate', negate ? true : undefined))
}

/** Splits a path into its parent path and the index in the parent; null for the root or a bad path. */
function parentOf(
  root: Node,
  path: Path,
): { parent: GroupNode; parentPath: Path; index: number } | null {
  const steps = parsePath(path)
  if (steps === null || steps.length === 0) return null
  const parentPath = steps.slice(0, -1).join('.')
  const parent = getAt(root, parentPath)
  const index = steps[steps.length - 1] as number
  if (parent?.type !== 'group' || parent.children[index] === undefined) return null
  return { parent, parentPath, index }
}

/** Replaces the children of the group at `groupPath`. */
function setChildren(root: Node, groupPath: Path, children: Node[]): Node {
  return mapAt(root, parsePath(groupPath) ?? [], (n) =>
    n.type === 'group' ? { ...n, children } : n,
  )
}

/** Removes a part; refused for the root and for the last child of a group (a group needs a child). */
export function removeAt(root: Node, path: Path): Node {
  const found = parentOf(root, path)
  if (found === null || found.parent.children.length <= 1) return root
  return setChildren(
    root,
    found.parentPath,
    found.parent.children.filter((_, i) => i !== found.index),
  )
}

/** Inserts a deep copy of a part right after itself; refused for the root. */
export function duplicateAt(root: Node, path: Path): Node {
  const found = parentOf(root, path)
  if (found === null) return root
  const children = found.parent.children.slice()
  children.splice(found.index + 1, 0, structuredClone(found.parent.children[found.index]) as Node)
  return setChildren(root, found.parentPath, children)
}

/** Inserts a true/false part into a group at an index (0..length); anything else is refused. */
export function insertAt(root: Node, groupPath: Path, index: number, node: Node): Node {
  const group = getAt(root, groupPath)
  if (group?.type !== 'group' || !isTrueFalse(node)) return root
  if (!Number.isInteger(index) || index < 0 || index > group.children.length) return root
  const children = group.children.slice()
  children.splice(index, 0, node)
  return setChildren(root, groupPath, children)
}

/**
 * Moves a part into a group; `index` is the position in the destination AFTER the part is taken out.
 * Refused for the root, a non-group destination, a destination inside the moved part, or when the
 * move would leave the source group empty.
 */
export function moveTo(root: Node, fromPath: Path, toGroupPath: Path, index: number): Node {
  const found = parentOf(root, fromPath)
  const toSteps = parsePath(toGroupPath)
  if (found === null || toSteps === null) return root
  const moved = found.parent.children[found.index] as Node
  if (toGroupPath === fromPath || toGroupPath.startsWith(`${fromPath}.`)) return root
  if (getAt(root, toGroupPath)?.type !== 'group') return root
  const sameGroup = toGroupPath === found.parentPath
  if (found.parent.children.length <= 1 && !sameGroup) return root
  const removed = removeRaw(root, found.parentPath, found.index)
  // taking the part out shifts later siblings of the source up by one: follow that in the destination path
  const fromSteps = parsePath(found.parentPath) as number[]
  const shifted = toSteps.slice()
  if (shifted.length > fromSteps.length && fromSteps.every((s, i) => s === shifted[i])) {
    const at = shifted[fromSteps.length] as number
    if (at > found.index) shifted[fromSteps.length] = at - 1
  }
  const result = insertAt(removed, shifted.join('.'), index, moved)
  return result === removed ? root : result
}

/** Removes one child with no safety check (used by moveTo, which does its own). */
function removeRaw(root: Node, groupPath: Path, index: number): Node {
  const group = getAt(root, groupPath) as GroupNode
  return setChildren(
    root,
    groupPath,
    group.children.filter((_, i) => i !== index),
  )
}

/** Replaces the part at a path with another true/false part (the root too); anything else is refused. */
export function replaceAt(root: Node, path: Path, node: Node): Node {
  const steps = parsePath(path)
  if (steps === null || getAt(root, path) === undefined || !isTrueFalse(node)) return root
  return mapAt(root, steps, () => node)
}
