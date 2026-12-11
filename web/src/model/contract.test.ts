import counts from './samples/counts.json'
import { countParts, parseTree } from './tree'

const files = import.meta.glob<unknown>('./samples/*.json', { eager: true, import: 'default' })
const samples = Object.entries(files).filter(([path]) => !path.endsWith('counts.json'))

describe('library samples', () => {
  it('has all three samples', () => {
    expect(samples).toHaveLength(3)
  })
  it.each(samples)('%s parses, counts and round-trips', (path, sample) => {
    const name = path.replace('./samples/', '')
    const result = parseTree(sample)
    expect(result.ok).toBe(true)
    if (!result.ok) return
    expect(countParts(result.tree)).toBe((counts as Record<string, number>)[name])
    expect(JSON.stringify(result.tree)).toBe(JSON.stringify(sample))
  })
  it('records the known counts', () => {
    expect(Object.values(counts).sort((a, b) => a - b)).toEqual([41, 54, 82])
  })
})
