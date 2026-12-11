import { cmp, sampleTree } from './fixtures'
import {
  childPath,
  countSwitchedOff,
  effectiveOn,
  effectiveOnMap,
  getAt,
  hasOnCompare,
  trueFalsePaths,
} from './paths'

describe('paths', () => {
  it('lists true/false parts depth first, switched-off ones included', () => {
    expect(trueFalsePaths(sampleTree()).map((p) => p.path)).toEqual(['', '0', '1', '1.0', '1.1'])
  })
  it('builds child paths', () => {
    expect(childPath('', 0)).toBe('0')
    expect(childPath('1', 0)).toBe('1.0')
  })
  it('finds nodes', () => {
    const tree = sampleTree()
    expect(getAt(tree, '1.1')).toEqual(cmp(3))
    expect(getAt(tree, '')).toBe(tree)
    expect(getAt(tree, '9')).toBeUndefined()
    expect(getAt(tree, '0.0')).toBeUndefined()
    expect(getAt(tree, 'a')).toBeUndefined()
  })
})

describe('countSwitchedOff', () => {
  it('counts own switches and everything under an off group', () => {
    const c = (extra: object = {}) =>
      ({
        type: 'compare',
        op: '>',
        left: { type: 'field', name: 'close' },
        right: { type: 'number', value: 1 },
        ...extra,
      }) as const
    expect(countSwitchedOff(c())).toBe(0)
    expect(countSwitchedOff(c({ enabled: false }))).toBe(1)
    const tree = {
      type: 'group',
      mode: 'all',
      children: [
        c({ enabled: false }),
        { type: 'group', mode: 'any', enabled: false, children: [c(), c()] },
        c(),
      ],
    } as const
    expect(countSwitchedOff(tree as never)).toBe(4)
  })
  it('effectiveOn: an off ancestor turns descendants off', () => {
    const tree = {
      type: 'group',
      mode: 'all',
      children: [
        cmp(1),
        { type: 'group', mode: 'any', enabled: false, children: [cmp(2), cmp(3)] },
      ],
    } as never
    expect(effectiveOn(tree, '0')).toBe(true)
    expect(effectiveOn(tree, '1.0')).toBe(false)
    expect(effectiveOn(tree, '9')).toBe(false)
    expect(effectiveOnMap(tree).get('')).toBe(true)
  })
  it('hasOnCompare is false when every compare is off or under an off group', () => {
    expect(hasOnCompare(cmp(1))).toBe(true)
    expect(hasOnCompare(cmp(1, { enabled: false }))).toBe(false)
    const tree = {
      type: 'group',
      mode: 'all',
      children: [
        cmp(1, { enabled: false }),
        { type: 'group', mode: 'all', enabled: false, children: [cmp(2)] },
      ],
    } as never
    expect(hasOnCompare(tree)).toBe(false)
  })
})
