import { shouldWarnOnLeave } from './guard'
import { cmp, sampleTree } from './fixtures'
import { setEnabled } from './edit'

describe('shouldWarnOnLeave', () => {
  it('is false when the saved tree is the current tree', () => {
    const tree = sampleTree()
    expect(shouldWarnOnLeave(tree, tree)).toBe(false)
    expect(shouldWarnOnLeave(sampleTree(), sampleTree())).toBe(false)
  })
  it('is true after an edit that was not saved', () => {
    const saved = sampleTree()
    expect(shouldWarnOnLeave(saved, setEnabled(saved, '0', false))).toBe(true)
    expect(shouldWarnOnLeave(cmp(1), cmp(2))).toBe(true)
  })
  it('is false when nothing was ever saved and there is nothing to compare', () => {
    expect(shouldWarnOnLeave(null, sampleTree())).toBe(false)
  })
})
