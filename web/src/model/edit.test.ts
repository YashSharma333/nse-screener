import {
  duplicateAt,
  insertAt,
  moveTo,
  removeAt,
  replaceAt,
  setEnabled,
  setGroupMode,
  setLabel,
  setNote,
} from './edit'
import { cmp, sampleTree } from './fixtures'
import { getAt } from './paths'
import type { GroupNode, Node } from './tree'

/** The children of a group (empty for anything else). */
function kids(n: Node): Node[] {
  return n.type === 'group' ? n.children : []
}

/** Runs an edit and proves the input did not change. */
function untouched<T>(run: (tree: GroupNode) => T): T {
  const tree = sampleTree()
  const before = JSON.parse(JSON.stringify(tree)) as unknown
  const out = run(tree)
  expect(tree).toEqual(before)
  return out
}

describe('setEnabled', () => {
  it('sets only that node', () => {
    const tree = untouched((t) => setEnabled(t, '1.1', false))
    expect(getAt(tree, '1.1')).toEqual(cmp(3, { enabled: false }))
    expect(getAt(tree, '1.0')).toEqual(cmp(2, { enabled: false }))
    expect(getAt(tree, '0')).toEqual(cmp(1))
  })
  it('removes the key when switched back on', () => {
    const tree = untouched((t) => setEnabled(t, '1.0', true))
    expect(JSON.stringify(tree)).not.toContain('enabled')
    expect(Object.keys(getAt(tree, '1.0') ?? {})).toEqual(['type', 'op', 'left', 'right'])
  })
  it('keeps the field order of the backend', () => {
    const t = setEnabled(setNote(sampleTree(), '0', 'hi'), '0', false)
    expect(Object.keys(getAt(t, '0') ?? {})).toEqual([
      'type',
      'op',
      'left',
      'right',
      'enabled',
      'note',
    ])
  })
  it('refuses a missing path', () => {
    const tree = sampleTree()
    expect(setEnabled(tree, '9', false)).toBe(tree)
  })
})

describe('setNote and setLabel', () => {
  it('sets, replaces and removes a note', () => {
    const a = untouched((t) => setNote(t, '0', 'hello'))
    expect(getAt(a, '0')).toMatchObject({ note: 'hello' })
    expect(JSON.stringify(setNote(a, '0', null))).not.toContain('note')
    expect(JSON.stringify(setNote(a, '0', ''))).not.toContain('note')
  })
  it('refuses a note that is too long', () => {
    const tree = sampleTree()
    expect(setNote(tree, '0', 'x'.repeat(201))).toBe(tree)
    expect(setNote(tree, '0', 'x'.repeat(200))).not.toBe(tree)
  })
  it('sets a label on groups only', () => {
    const tree = sampleTree()
    expect(setLabel(tree, '0', 'x')).toBe(tree)
    const labelled = untouched((t) => setLabel(t, '1', 'Trend'))
    expect(getAt(labelled, '1')).toMatchObject({ label: 'Trend' })
    expect(JSON.stringify(setLabel(labelled, '1', null))).not.toContain('label')
    expect(setLabel(tree, '1', 'x'.repeat(201))).toBe(tree)
  })
})

describe('setGroupMode', () => {
  it('changes a group and refuses a compare', () => {
    const tree = sampleTree()
    expect(untouched((t) => setGroupMode(t, '1', 'any_2'))).not.toEqual(tree)
    expect(getAt(setGroupMode(tree, '1', 'any_2'), '1')).toMatchObject({ mode: 'any_2' })
    expect(setGroupMode(tree, '0', 'any')).toBe(tree)
  })
})

describe('removeAt', () => {
  it('removes a child', () => {
    const tree = untouched((t) => removeAt(t, '1.0'))
    expect((getAt(tree, '1') as GroupNode).children).toEqual([cmp(3)])
  })
  it('refuses the root, the last child and a missing path', () => {
    const tree = sampleTree()
    expect(removeAt(tree, '')).toBe(tree)
    const one = removeAt(tree, '1.0')
    expect(removeAt(one, '1.0')).toBe(one)
    expect(removeAt(tree, '7')).toBe(tree)
  })
})

describe('duplicateAt', () => {
  it('inserts a deep copy right after', () => {
    const tree = untouched((t) => duplicateAt(t, '0'))
    expect(kids(tree)).toHaveLength(3)
    expect(kids(tree)[1]).toEqual(kids(tree)[0])
    expect(kids(tree)[1]).not.toBe(kids(tree)[0])
    expect(kids(tree)[2]).toEqual(sampleTree().children[1])
  })
  it('refuses the root', () => {
    const tree = sampleTree()
    expect(duplicateAt(tree, '')).toBe(tree)
  })
})

describe('insertAt', () => {
  it('inserts into a group', () => {
    const tree = untouched((t) => insertAt(t, '1', 1, cmp(9)))
    expect(getAt(tree, '1.1')).toEqual(cmp(9))
    expect(getAt(tree, '1.2')).toEqual(cmp(3))
  })
  it('refuses a compare as the target, a number node and a bad index', () => {
    const tree = sampleTree()
    expect(insertAt(tree, '0', 0, cmp(9))).toBe(tree)
    expect(insertAt(tree, '', 0, { type: 'number', value: 1 })).toBe(tree)
    expect(insertAt(tree, '', 5, cmp(9))).toBe(tree)
    expect(insertAt(tree, '', -1, cmp(9))).toBe(tree)
  })
})

describe('moveTo', () => {
  it('refuses a group into itself or its descendants', () => {
    const tree = sampleTree()
    expect(moveTo(tree, '1', '1', 0)).toBe(tree)
    expect(moveTo(tree, '', '1', 0)).toBe(tree)
  })
  it('refuses a compare as the destination', () => {
    const tree = sampleTree()
    expect(moveTo(tree, '1.0', '0', 0)).toBe(tree)
  })
  it('moves into another group; index counts after the removal', () => {
    const tree = untouched((t) => moveTo(t, '0', '1', 1))
    // after removal the tree is group[group[off, c3]]: group is now at "0"
    expect(kids(tree)).toHaveLength(1)
    expect((kids(tree)[0] as GroupNode).children).toEqual([
      cmp(2, { enabled: false }),
      cmp(1),
      cmp(3),
    ])
  })
  it('reorders inside a group', () => {
    const tree = untouched((t) => moveTo(t, '0', '', 1))
    expect(kids(tree)).toEqual([sampleTree().children[1], cmp(1)])
  })
  it('refuses to empty the source group', () => {
    const base = removeAt(sampleTree(), '1.0')
    // group "1" has only cmp(3); moving it out to the root would empty it
    expect(moveTo(base, '1.0', '', 0)).toBe(base)
  })
  it('moves a node out to an earlier parent', () => {
    const tree = untouched((t) => moveTo(t, '1.1', '', 0))
    expect(kids(tree)[0]).toEqual(cmp(3))
    expect((kids(tree)[2] as GroupNode).children).toEqual([cmp(2, { enabled: false })])
  })
})

describe('replaceAt', () => {
  it('replaces a part', () => {
    const tree = untouched((t) => replaceAt(t, '1.1', cmp(7)))
    expect(getAt(tree, '1.1')).toEqual(cmp(7))
  })
  it('replaces the root and refuses non true/false parts or missing paths', () => {
    const tree = sampleTree()
    expect(replaceAt(tree, '', cmp(7))).toEqual(cmp(7))
    expect(replaceAt(tree, '', { type: 'number', value: 1 })).toBe(tree)
    expect(replaceAt(tree, '8', cmp(7))).toBe(tree)
  })
})

describe('no-op edits return the same reference', () => {
  it('does not change anything that is already so', () => {
    const tree = sampleTree()
    expect(setEnabled(tree, '0', true)).toBe(tree)
    expect(setEnabled(tree, '1.0', false)).toBe(tree)
    expect(setNote(tree, '0', null)).toBe(tree)
    expect(setNote(tree, '0', '')).toBe(tree)
    expect(setLabel(tree, '1', null)).toBe(tree)
    expect(setGroupMode(tree, '1', 'any')).toBe(tree)
  })
})
