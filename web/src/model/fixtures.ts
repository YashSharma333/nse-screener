import type { CompareNode, GroupNode } from './tree'

/** A small compare for tests: close > number. */
export function cmp(value: number, extra: Partial<CompareNode> = {}): CompareNode {
  return {
    type: 'compare',
    op: '>',
    left: { type: 'field', name: 'close' },
    right: { type: 'number', value },
    ...extra,
  }
}

/** group[compareA, group[compareB(enabled:false), compareC]] as in the plan. */
export function sampleTree(): GroupNode {
  return {
    type: 'group',
    mode: 'all',
    children: [
      cmp(1),
      { type: 'group', mode: 'any', children: [cmp(2, { enabled: false }), cmp(3)] },
    ],
  }
}
