import { cmp, sampleTree } from './fixtures'
import { countParts, isTrueFalse, MAX_PARTS, MAX_TEXT, parseTree } from './tree'

function failure(input: unknown): string {
  const result = parseTree(input)
  expect(result.ok).toBe(false)
  return result.ok ? '' : result.message
}

describe('parseTree', () => {
  it('accepts a valid tree and keeps it as is', () => {
    const tree = sampleTree()
    const result = parseTree(JSON.parse(JSON.stringify(tree)))
    expect(result.ok).toBe(true)
    if (result.ok) expect(JSON.stringify(result.tree)).toBe(JSON.stringify(tree))
  })

  it('refuses things that are not a part', () => {
    expect(failure('x')).toMatch(/the root/)
    expect(failure(null)).toMatch(/the root/)
    expect(failure({ type: 'nope' })).toMatch(/the root.*nope/)
  })

  it('names the path of a bad child', () => {
    const tree = {
      type: 'group',
      mode: 'all',
      children: [cmp(1), { type: 'group', mode: 'all', children: [cmp(1), { type: 'nope' }] }],
    }
    expect(failure(tree)).toContain('1.1')
  })

  it('refuses an empty group', () => {
    expect(failure({ type: 'group', mode: 'all', children: [] })).toMatch(/children/)
    const nested = {
      type: 'group',
      mode: 'all',
      children: [cmp(1), { type: 'group', mode: 'all', children: [] }],
    }
    expect(failure(nested)).toContain('1')
  })

  it('refuses a bad operator or mode', () => {
    expect(failure({ ...cmp(1), op: '~' })).toMatch(/op/)
    expect(failure({ type: 'group', mode: 'most', children: [cmp(1)] })).toMatch(/mode/)
  })

  it('names the operand location of a bad number part', () => {
    const tree = {
      type: 'group',
      mode: 'all',
      children: [
        cmp(1),
        {
          type: 'group',
          mode: 'all',
          children: [cmp(1), { ...cmp(1), left: { type: 'field', name: 'nope' } }],
        },
      ],
    }
    expect(failure(tree)).toContain('1.1.left')
  })

  it('refuses missing required fields and unknown keys', () => {
    expect(failure({ type: 'compare', op: '>', left: { type: 'field', name: 'close' } })).toMatch(
      /right/,
    )
    expect(failure({ ...cmp(1), extra: 1 })).toMatch(/extra/)
  })

  it('refuses text longer than the limit, naming the path', () => {
    const long = 'x'.repeat(10000)
    const tree = {
      type: 'group',
      mode: 'all',
      children: [cmp(1), { type: 'group', mode: 'all', label: long, children: [cmp(1)] }],
    }
    expect(failure(tree)).toContain('1')
    expect(failure(tree)).toMatch(/label/)
    expect(failure({ ...cmp(1), note: 'x'.repeat(MAX_TEXT + 1) })).toMatch(/note/)
    expect(parseTree({ ...cmp(1), note: 'x'.repeat(MAX_TEXT) }).ok).toBe(true)
  })

  it('refuses more than 300 parts', () => {
    const children = Array.from({ length: 150 }, (_, i) => cmp(i))
    const message = failure({ type: 'group', mode: 'all', children })
    expect(message).toContain('limit is 300')
  })

  it('does not overflow the stack on a very deep input', () => {
    let deep: unknown = cmp(1)
    for (let i = 0; i < 100_000; i++) deep = { type: 'group', mode: 'all', children: [deep] }
    expect(failure(deep)).toContain('limit is 300')
  })

  it('checks indicator params and source', () => {
    const ok = {
      type: 'indicator',
      name: 'sma',
      params: { length: 50 },
      source: { type: 'field', name: 'close' },
      days_ago: 1,
    }
    expect(parseTree({ ...cmp(1), left: ok }).ok).toBe(true)
    expect(failure({ ...cmp(1), left: { ...ok, params: { length: [1] } } })).toMatch(/left.*params/)
    expect(failure({ ...cmp(1), left: { ...ok, days_ago: -1 } })).toMatch(/left.*days_ago/)
  })
})

describe('countParts and isTrueFalse', () => {
  it('counts every object, params included', () => {
    expect(countParts(cmp(1))).toBe(3)
    expect(countParts({ type: 'indicator', name: 'sma', params: { length: 5 } })).toBe(2)
    expect(MAX_PARTS).toBe(300)
  })

  it('tells true/false parts', () => {
    expect(isTrueFalse(cmp(1))).toBe(true)
    expect(isTrueFalse(sampleTree())).toBe(true)
    expect(isTrueFalse({ type: 'number', value: 1 })).toBe(false)
  })
})

describe('window source', () => {
  it('needs a true/false source for count and a number for the rest', () => {
    const count = { type: 'window', stat: 'count', length: 5, source: cmp(1) }
    expect(parseTree({ ...cmp(1), left: count }).ok).toBe(true)
    const max = { type: 'window', stat: 'max', length: 5, source: cmp(1) }
    expect(parseTree({ ...cmp(1), left: max }).ok).toBe(false)
  })
})
