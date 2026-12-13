// Places in a condition tree, in the backend's path format (src/conditions/paths.py).
import { type CompareNode, type GroupNode, type Node } from './tree'

/** A place in the tree: "" is the root, "1.0" is child 0 of child 1 (the original tree, switched-off parts included). */
export type Path = string

/** The path of a group's child at the given index. */
export function childPath(parent: Path, index: number): Path {
  return parent === '' ? String(index) : `${parent}.${String(index)}`
}

/** Splits a path into child indexes, or null when it is not a valid path. */
export function parsePath(path: Path): number[] | null {
  if (path === '') return []
  const steps = path.split('.')
  return steps.every((s) => /^(0|[1-9]\d*)$/.test(s)) ? steps.map(Number) : null
}

/** The node at a path, or undefined when there is none (paths only walk through group children). */
export function getAt(root: Node, path: Path): Node | undefined {
  const steps = parsePath(path)
  if (steps === null) return undefined
  let node: Node | undefined = root
  for (const step of steps) {
    if (node?.type !== 'group') return undefined
    node = node.children[step]
  }
  return node
}

/** The root and every group child at any depth, depth first, like the backend's true_false_paths. */
export function trueFalsePaths(root: Node): Array<{ path: Path; node: CompareNode | GroupNode }> {
  const found: Array<{ path: Path; node: CompareNode | GroupNode }> = []
  if (root.type !== 'group' && root.type !== 'compare') return found
  const stack: Array<{ path: Path; node: CompareNode | GroupNode }> = [{ path: '', node: root }]
  while (stack.length > 0) {
    const item = stack.pop() as { path: Path; node: CompareNode | GroupNode }
    found.push(item)
    if (item.node.type !== 'group') continue
    const kids = item.node.children
    for (let i = kids.length - 1; i >= 0; i--) {
      const child = kids[i]
      if (child && (child.type === 'group' || child.type === 'compare')) {
        stack.push({ path: childPath(item.path, i), node: child })
      }
    }
  }
  return found
}

/** How many rules and groups are effectively switched off: their own `enabled` is false or an ancestor group is off. */
export function countSwitchedOff(root: Node): number {
  const off = new Map<Path, boolean>()
  let count = 0
  // trueFalsePaths lists a group before its children, so the parent's state is known
  for (const { path, node } of trueFalsePaths(root)) {
    const cut = path.lastIndexOf('.')
    const parent = path === '' ? undefined : off.get(cut === -1 ? '' : path.slice(0, cut))
    const isOff = parent === true || node.enabled === false
    off.set(path, isOff)
    if (isOff) count += 1
  }
  return count
}

/** For every true/false path: is it effectively on (its own `enabled` is not false and no ancestor group is off)? */
export function effectiveOnMap(root: Node): Map<Path, boolean> {
  const on = new Map<Path, boolean>()
  for (const { path, node } of trueFalsePaths(root)) {
    const cut = path.lastIndexOf('.')
    const parent = path === '' ? undefined : on.get(cut === -1 ? '' : path.slice(0, cut))
    on.set(path, parent !== false && node.enabled !== false)
  }
  return on
}

/** Is the part at `path` effectively on? False for an unknown path. */
export function effectiveOn(root: Node, path: Path): boolean {
  return effectiveOnMap(root).get(path) ?? false
}

/** True when at least one compare is effectively on (a scan with none is refused by the API with 422). */
export function hasOnCompare(root: Node): boolean {
  const on = effectiveOnMap(root)
  return trueFalsePaths(root).some(
    ({ path, node }) => node.type === 'compare' && on.get(path) === true,
  )
}
