import {
  daysAgoText,
  defaultIndicator,
  describeOperand,
  indicatorLabel,
  operandChoices,
} from './catalog'
import type { CatalogResponse } from '@/api/types'
import { parseTree } from './tree'
import { sampleCatalog } from './samples/catalog'
import type { IndicatorNode, Node } from './tree'

const catalog = sampleCatalog()
// the real API answer (indexes is empty, types are int/float/str, true_range has no parameters)
const real = Object.values(
  import.meta.glob<CatalogResponse>('../../e2e/fixtures/catalog.json', {
    eager: true,
    import: 'default',
  }),
)[0] as CatalogResponse

describe('against the real catalog answer', () => {
  it('describes every indicator with its engine default source', () => {
    for (const ind of real.indicators) {
      const node = defaultIndicator(ind.name, real)
      const text = describeOperand(node, real)
      expect(text.startsWith(`${indicatorLabel(ind.name)}(`)).toBe(true)
      if (ind.parameters.some((p) => p.name === 'source')) expect(text).toContain('Close')
    }
    expect(describeOperand({ type: 'indicator', name: 'sma' }, real)).toBe('SMA(Close, 20)')
    expect(describeOperand(defaultIndicator('true_range', real), real)).toBe('TRUE_RANGE()')
  })
  it('sets every real parameter (except the source) to its default', () => {
    const bb = defaultIndicator('bollinger_bands', real)
    expect(bb.params).toEqual({ length: 20, std: 2, output: 'upper' })
  })
  it('makes only trees the shape check accepts, for every choice', () => {
    const choices = operandChoices(real)
    expect(choices.length).toBeGreaterThan(30)
    for (const c of choices) {
      const tree = {
        type: 'compare',
        op: real.compare_ops[0],
        left: c.make(),
        right: { type: 'number', value: 1 },
      }
      const parsed = parseTree(tree)
      expect(parsed, c.label).toEqual({ ok: true, tree })
    }
  })
  it('has no Index section when the catalog lists no indexes', () => {
    expect(operandChoices(real).some((c) => c.section === 'Index')).toBe(false)
  })
})

describe('small catalogs and edge cases', () => {
  const empty: CatalogResponse = {
    ...catalog,
    fields: [],
    index_fields: [],
    indexes: [],
    indicators: [],
  }
  it('describing never throws on an empty catalog', () => {
    expect(describeOperand({ type: 'indicator', name: 'sma' }, empty)).toBe('SMA()')
    expect(describeOperand({ type: 'index', index: 'NIFTY 50' }, empty)).toBe('NIFTY 50')
    expect(describeOperand({ type: 'field', name: 'close' }, empty)).toBe('Close')
  })
  it('reads a window of one day as "Max(1, High)"', () => {
    const win = {
      type: 'window',
      stat: 'max',
      length: 1,
      source: { type: 'field', name: 'high' },
    } as const
    expect(describeOperand(win, catalog)).toBe('Max(1, High)')
  })
})

describe('describeOperand', () => {
  it('describes fields, indicators, indexes and windows', () => {
    expect(describeOperand({ type: 'field', name: 'close' }, catalog)).toBe('Close')
    expect(describeOperand({ type: 'field', name: 'close', days_ago: 1 }, catalog)).toBe(
      'Close 1 day ago',
    )
    expect(describeOperand({ type: 'field', name: 'market_cap', days_ago: 5 }, catalog)).toBe(
      'Market cap 5 days ago',
    )
    expect(describeOperand({ type: 'field', name: 'rs_rating', days_ago: 1 }, catalog)).toBe(
      'RS Rating 1 day ago',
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
    expect(describeOperand(win, catalog)).toBe('Max(20, High)')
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

describe('no price names typed in the rule builder', () => {
  // The global test above cannot cover close/open: model/tree.ts mirrors the backend's node
  // shapes, pages/Screener.tsx starts a new scan with a close rule, and the results table has
  // columns of its own. The rule-builder code itself must take every field name from the catalog.
  it('has no close, open, high, low or volume literal in catalog.ts or components/rules', () => {
    const files = import.meta.glob<string>(
      ['/src/model/catalog.ts', '/src/components/rules/*.tsx', '!/src/components/rules/*.test.tsx'],
      { eager: true, query: '?raw', import: 'default' },
    )
    expect(Object.keys(files).length).toBeGreaterThan(8)
    const hits = Object.entries(files)
      .filter(([, text]) => /["'`](close|open|high|low|volume)["'`]/.test(text))
      .map(([path]) => path)
    expect(hits).toEqual([])
  })
})

describe('daysAgoText', () => {
  it('says Daily for today and "N day ago" for any other number', () => {
    expect(daysAgoText(undefined)).toBe('Daily')
    expect(daysAgoText(0)).toBe('Daily')
    expect(daysAgoText(1)).toBe('1 day ago')
    expect(daysAgoText(10)).toBe('10 day ago')
  })
})
