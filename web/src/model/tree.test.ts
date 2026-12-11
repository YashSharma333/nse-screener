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

describe('null on optional keys', () => {
  const sma = {
    type: 'indicator',
    name: 'sma',
    params: { length: 5 },
    source: null,
    days_ago: null,
  }
  it('treats null as absent and drops the key', () => {
    const result = parseTree({ ...cmp(1), left: sma, note: null, enabled: null })
    expect(result.ok).toBe(true)
    if (!result.ok) return
    const text = JSON.stringify(result.tree)
    expect(text).not.toContain('null')
    expect(text).not.toContain('source')
    expect(text).not.toContain('note')
  })
  it('refuses null on a required field, naming the path', () => {
    expect(failure({ ...cmp(1), op: null })).toMatch(/the root.*op/)
    const tree = { type: 'group', mode: 'all', children: [cmp(1), { ...cmp(1), op: null }] }
    expect(failure(tree)).toMatch(/1.*op/)
  })
  it('refuses a null required part', () => {
    expect(failure({ ...cmp(1), left: null })).toContain('left')
  })
})

describe('params count as parts', () => {
  const indicator = { type: 'indicator', name: 'sma', params: { length: 5 } } // 2 objects
  /** A group of compares whose left side is an indicator: 1 + n * (compare 1 + right 1 + indicator 2) objects. */
  function build(n: number): unknown {
    return {
      type: 'group',
      mode: 'all',
      children: Array.from({ length: n }, () => ({ ...cmp(1), left: indicator })),
    }
  }
  it('accepts exactly 300 and refuses 301 by the params-inclusive count', () => {
    // 1 + 4n = 297 for n = 74; add one bare compare (3) to reach 300
    const exact = build(74) as { children: unknown[] }
    exact.children.push(cmp(1))
    expect(parseTree(exact).ok).toBe(true)
    const over = build(74) as { children: unknown[] }
    over.children.push({ ...cmp(1), left: indicator }) // 297 + 4 = 301
    expect(failure(over)).toContain('limit is 300')
  })
  it('a tree under 300 nodes but over 300 objects is refused, like the API', () => {
    const tree = build(75) // 75 * 3 nodes + 1 = 226 nodes (indicator is one node), 301 objects
    expect(failure(tree)).toContain('limit is 300')
  })
  it('shares nothing with the input (params are copied)', () => {
    const input = { ...cmp(1), left: { type: 'indicator', name: 'sma', params: { length: 5 } } }
    const result = parseTree(input)
    if (!result.ok || result.tree.type !== 'compare' || result.tree.left.type !== 'indicator')
      throw new Error('bad')
    expect(result.tree.left.params).not.toBe(input.left.params)
    expect(result.tree.left.params).toEqual({ length: 5 })
  })
})
