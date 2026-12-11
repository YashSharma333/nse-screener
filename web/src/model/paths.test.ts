import { cmp, sampleTree } from './fixtures'
import { childPath, getAt, trueFalsePaths } from './paths'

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
