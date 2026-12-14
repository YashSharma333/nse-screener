import { defaultIndicator, describeOperand, operandChoices } from './catalog'
import { sampleCatalog } from './samples/catalog'
import type { IndicatorNode, Node } from './tree'

const catalog = sampleCatalog()

describe('describeOperand', () => {
  it('describes fields, indicators, indexes and windows', () => {
    expect(describeOperand({ type: 'field', name: 'close' }, catalog)).toBe('Close')
    expect(describeOperand({ type: 'field', name: 'close', days_ago: 1 }, catalog)).toBe(
      'Close 1 day ago',
    )
    expect(describeOperand({ type: 'field', name: 'market_cap', days_ago: 5 }, catalog)).toBe(
      'Market cap 5 days ago',
    )
    expect(
      describeOperand({ type: 'indicator', name: 'sma', params: { length: 50 } }, catalog),
    ).toBe('SMA(Close, 50)')
    expect(describeOperand({ type: 'index', index: 'NIFTY 500', name: 'close' }, catalog)).toBe(
      'NIFTY 500 Close',
    )
    const win: Node = {
      type: 'window',
      stat: 'max',
      length: 20,
      source: { type: 'field', name: 'high' },
    }
    expect(describeOperand(win, catalog)).toBe('Max(High, 20 days)')
    expect(describeOperand({ type: 'number', value: 2.5 }, catalog)).toBe('2.5')
  })
})

describe('defaultIndicator', () => {
  it('sets every parameter to the catalog default, leaving out the source', () => {
    const node = defaultIndicator('macd', catalog)
    expect(node).toEqual({
      type: 'indicator',
      name: 'macd',
      params: { fast: 12, slow: 26, signal: 9, output: 'line' },
    })
  })
  it('refuses an unknown name', () => {
    expect(() => defaultIndicator('nope', catalog)).toThrow()
  })
})

describe('operandChoices', () => {
  const choices = operandChoices(catalog)
  it('lists the sections in order', () => {
    const seen: string[] = []
    for (const c of choices) if (!seen.includes(c.section)) seen.push(c.section)
    expect(seen).toEqual(['Build', 'Price', 'Index', 'Indicators', 'Math'])
  })
  it('offers exactly what the catalog has', () => {
    const made = choices.map((c) => c.make())
    const names = (type: string, key: 'name' | 'stat' | 'op') =>
      new Set(
        made
          .filter((n) => n.type === type)
          .map((n) => (n as unknown as Record<string, string>)[key]),
      )
    expect(names('indicator', 'name')).toEqual(new Set(catalog.indicators.map((i) => i.name)))
    expect(names('field', 'name')).toEqual(new Set(catalog.fields))
    expect(names('window', 'stat')).toEqual(new Set(catalog.window_stats))
    expect(names('func', 'name')).toEqual(new Set(catalog.functions))
    expect(names('math', 'op')).toEqual(new Set(catalog.math_ops))
    expect(
      new Set(made.filter((n) => n.type === 'index').map((n) => (n as { index: string }).index)),
    ).toEqual(new Set(catalog.indexes))
    const ind = made.find((n) => n.type === 'indicator') as IndicatorNode
    expect(ind.params).toBeDefined()
  })
  it('gives every choice a label', () => {
    expect(choices.every((c) => c.label.trim() !== '')).toBe(true)
  })
})

describe('no engine names typed in the app', () => {
  it('has no rsi, sma or crossed_above literal outside tests and samples', () => {
    const files = import.meta.glob<string>(
      ['/src/**/*.{ts,tsx}', '!/src/**/*.test.{ts,tsx}', '!/src/**/samples/**', '!/src/**/*.d.ts'],
      { eager: true, query: '?raw', import: 'default' },
    )
    expect(Object.keys(files).length).toBeGreaterThan(10)
    const hits = Object.entries(files)
      // model/tree.ts mirrors the backend's node shapes (COMPARE_OPS): the one allowed list
      .filter(([path]) => !path.endsWith('/model/tree.ts'))
      .filter(([, text]) => /["'`](rsi|sma|crossed_above)["'`]/.test(text))
      .map(([path]) => path)
    expect(hits).toEqual([])
  })
})
