import { act, renderHook } from '@testing-library/react'
import { cmp, sampleTree } from '../model/fixtures'
import { MAX_PARTS, type Node } from '../model/tree'
import { __resetForTests, strategyJson, useMyScans, type MyScan } from './myScans'

const KEY = 'nse.myScans.v1'
const files = import.meta.glob<unknown>('../model/samples/*.json', {
  eager: true,
  import: 'default',
})
const samples = Object.entries(files).filter(([path]) => !path.endsWith('counts.json'))

beforeEach(() => {
  localStorage.clear()
  __resetForTests()
})
afterEach(() => {
  vi.restoreAllMocks()
})

function setup() {
  return renderHook(() => useMyScans())
}

describe('add, update, remove, duplicate', () => {
  it('adds a scan with an id, timestamps and persists it', () => {
    const { result } = setup()
    let added = result.current.scans[0] as MyScan
    act(() => {
      added = result.current.add('A', 'desc', sampleTree())
    })
    expect(added.id).toMatch(/^my-[0-9a-f-]{36}$/)
    expect(result.current.scans).toHaveLength(1)
    expect(added.createdAt).toBe(added.updatedAt)
    const stored = JSON.parse(localStorage.getItem(KEY) ?? '') as {
      version: number
      scans: unknown[]
    }
    expect(stored.version).toBe(1)
    expect(stored.scans).toHaveLength(1)
  })
  it('updates name, description and condition and bumps updatedAt', () => {
    vi.useFakeTimers()
    vi.setSystemTime(new Date('2026-01-01T00:00:00Z'))
    const { result } = setup()
    let id = ''
    act(() => {
      id = result.current.add('A', '', cmp(1)).id
    })
    vi.setSystemTime(new Date('2026-01-02T00:00:00Z'))
    act(() => {
      result.current.update(id, { name: 'B', description: 'd', condition: cmp(2) })
    })
    vi.useRealTimers()
    const scan = result.current.scans[0] as MyScan
    expect(scan.name).toBe('B')
    expect(scan.description).toBe('d')
    expect(scan.condition).toEqual(cmp(2))
    expect(scan.createdAt).toBe('2026-01-01T00:00:00.000Z')
    expect(scan.updatedAt).toBe('2026-01-02T00:00:00.000Z')
  })
  it('refuses an invalid condition in update and changes nothing', () => {
    const { result } = setup()
    let id = ''
    act(() => {
      id = result.current.add('A', '', cmp(1)).id
    })
    const before = result.current.scans[0]
    act(() => {
      result.current.update(id, { condition: { type: 'nope' } as unknown as Node })
    })
    expect(result.current.scans[0]).toBe(before)
  })
  it('ignores an unknown id in update and remove', () => {
    const { result } = setup()
    act(() => {
      result.current.add('A', '', cmp(1))
    })
    const before = result.current.scans
    act(() => {
      result.current.update('my-none', { name: 'x' })
      result.current.remove('my-none')
    })
    expect(result.current.scans).toBe(before)
  })
  it('removes a scan', () => {
    const { result } = setup()
    let id = ''
    act(() => {
      id = result.current.add('A', '', cmp(1)).id
    })
    act(() => {
      result.current.remove(id)
    })
    expect(result.current.scans).toEqual([])
  })
  it('duplicates as "Copy of X" with a new id, copiedFrom and fresh timestamps', () => {
    const { result } = setup()
    let original = result.current.scans[0] as MyScan
    let copy = original
    act(() => {
      original = result.current.add('X', 'd', cmp(1))
    })
    act(() => {
      copy = result.current.duplicate(original.id) as MyScan
    })
    expect(copy.name).toBe('Copy of X')
    expect(copy.id).not.toBe(original.id)
    expect(copy.copiedFrom).toBe(original.id)
    expect(copy.condition).toEqual(original.condition)
    expect(result.current.scans).toHaveLength(2)
  })
  it('caps a copied name at 100 characters', () => {
    const { result } = setup()
    let copy = result.current.scans[0] as MyScan
    act(() => {
      const original = result.current.add('n'.repeat(100), '', cmp(1))
      copy = result.current.duplicate(original.id) as MyScan
    })
    expect(copy.name).toHaveLength(100)
    expect(copy.name.startsWith('Copy of ')).toBe(true)
  })
})

describe('import and export', () => {
  it.each(samples)('imports the library condition %s as a strategy file', (_path, condition) => {
    const { result } = setup()
    const text = JSON.stringify({ name: 'S', description: 'D', entry: { condition } })
    let outcome: ReturnType<typeof result.current.importJson> | undefined
    act(() => {
      outcome = result.current.importJson(text)
    })
    expect(outcome?.ok).toBe(true)
    expect(result.current.scans).toHaveLength(1)
    expect(result.current.scans[0]?.name).toBe('S')
    expect(result.current.scans[0]?.condition).toEqual(condition)
  })
  it('imports a bare condition with a default name', () => {
    const { result } = setup()
    act(() => {
      result.current.importJson(JSON.stringify(sampleTree()))
    })
    expect(result.current.scans[0]?.name).toBe('Imported scan')
    expect(result.current.scans[0]?.description).toBe('')
  })
  it('fails on an empty group condition', () => {
    const { result } = setup()
    let outcome: ReturnType<typeof result.current.importJson> | undefined
    act(() => {
      outcome = result.current.importJson('{"type":"group","mode":"all","children":[]}')
    })
    expect(outcome?.ok).toBe(false)
    expect(result.current.scans).toEqual([])
  })
  it('refuses a number part at the top', () => {
    const { result } = setup()
    let outcome: ReturnType<typeof result.current.importJson> | undefined
    act(() => {
      outcome = result.current.importJson('{"type":"number","value":1}')
    })
    expect(outcome).toEqual({ ok: false, message: 'The top of a scan must be a rule or a group' })
  })
  it('refuses 301 parts with the limit message', () => {
    const { result } = setup()
    const children = Array.from({ length: MAX_PARTS }, (_, i) => cmp(i))
    let outcome: ReturnType<typeof result.current.importJson> | undefined
    act(() => {
      outcome = result.current.importJson(JSON.stringify({ type: 'group', mode: 'all', children }))
    })
    expect(outcome?.ok).toBe(false)
    expect(outcome && !outcome.ok && outcome.message).toContain('limit is 300')
    expect(result.current.scans).toEqual([])
  })
  it.each([
    ['not json', 'not json'],
    ['a list', '[1]'],
    ['null', 'null'],
    ['no condition', '{"name":"x","entry":{}}'],
  ])('refuses %s with a message', (_label, text) => {
    const { result } = setup()
    let outcome: ReturnType<typeof result.current.importJson> | undefined
    act(() => {
      outcome = result.current.importJson(text)
    })
    expect(outcome?.ok).toBe(false)
    expect(result.current.scans).toEqual([])
  })
  it('refuses a file over 1 MB before parsing', () => {
    const { result } = setup()
    let outcome: ReturnType<typeof result.current.importJson> | undefined
    act(() => {
      outcome = result.current.importJson(' '.repeat(1_000_001))
    })
    expect(outcome).toEqual({ ok: false, message: 'That file is too large for a scan' })
  })
  it('refuses a name over 100 and a description over 500 characters, naming the field', () => {
    const { result } = setup()
    const make = (name: string, description: string) =>
      JSON.stringify({ name, description, entry: { condition: sampleTree() } })
    let longName: ReturnType<typeof result.current.importJson> | undefined
    let longDesc: ReturnType<typeof result.current.importJson> | undefined
    act(() => {
      longName = result.current.importJson(make('n'.repeat(101), ''))
      longDesc = result.current.importJson(make('ok', 'd'.repeat(501)))
    })
    expect(longName && !longName.ok && longName.message).toContain('name')
    expect(longDesc && !longDesc.ok && longDesc.message).toContain('description')
    expect(result.current.scans).toEqual([])
  })
  it('exportOne is a pretty strategy-file shape that imports back', () => {
    const { result } = setup()
    let id = ''
    act(() => {
      id = result.current.add('Mine', 'About', sampleTree()).id
    })
    const text = result.current.exportOne(id)
    expect(text).toBe(JSON.stringify(JSON.parse(text), null, 2))
    expect(JSON.parse(text)).toEqual({
      name: 'Mine',
      description: 'About',
      entry: { condition: sampleTree() },
    })
    act(() => {
      result.current.importJson(text)
    })
    expect(result.current.scans).toHaveLength(2)
    expect(result.current.scans[1]?.condition).toEqual(sampleTree())
  })
  it('exportAll then import round-trips several scans, all at once', () => {
    const { result } = setup()
    act(() => {
      result.current.add('One', '1', cmp(1))
      result.current.add('Two', '2', sampleTree())
    })
    const backup = result.current.exportAll()
    expect((JSON.parse(backup) as { version: number }).version).toBe(1)
    act(() => {
      localStorage.clear()
      __resetForTests()
    })
    let outcome: ReturnType<typeof result.current.importJson> | undefined
    act(() => {
      outcome = result.current.importJson(backup)
    })
    expect(outcome?.ok).toBe(true)
    expect(outcome?.ok && outcome.scan.name).toBe('One')
    expect(result.current.scans.map((s) => s.name)).toEqual(['One', 'Two'])
    expect(result.current.scans[1]?.condition).toEqual(sampleTree())
  })
  it('rejects a whole backup when one scan is bad and changes nothing', () => {
    const { result } = setup()
    const backup = JSON.stringify({
      version: 1,
      scans: [
        { name: 'Good', description: '', condition: cmp(1) },
        { name: 'Bad', description: '', condition: { type: 'group', mode: 'all', children: [] } },
      ],
    })
    let outcome: ReturnType<typeof result.current.importJson> | undefined
    act(() => {
      outcome = result.current.importJson(backup)
    })
    expect(outcome?.ok).toBe(false)
    expect(outcome && !outcome.ok && outcome.message).toContain('Bad')
    expect(result.current.scans).toEqual([])
  })
  it('refuses a backup of a different version or with no scans', () => {
    const { result } = setup()
    const outcomes: boolean[] = []
    act(() => {
      outcomes.push(result.current.importJson('{"version":2,"scans":[]}').ok)
      outcomes.push(result.current.importJson('{"version":1,"scans":[]}').ok)
    })
    expect(outcomes).toEqual([false, false])
  })
})

describe('stored data', () => {
  it('starts empty with a problem on corrupt JSON and leaves the text until a save', () => {
    localStorage.setItem(KEY, '{broken')
    const { result } = setup()
    expect(result.current.scans).toEqual([])
    expect(result.current.problem).toBe(
      'Your saved scans could not be read, so the list starts empty. Download a backup next time. A copy of the unreadable data is kept in this browser when you next save.',
    )
    expect(localStorage.getItem(KEY)).toBe('{broken')
    act(() => {
      result.current.add('A', '', cmp(1))
    })
    expect(
      (JSON.parse(localStorage.getItem(KEY) ?? '') as { scans: unknown[] }).scans,
    ).toHaveLength(1)
  })
  it('leaves a future version untouched', () => {
    const text = JSON.stringify({ version: 2, scans: [] })
    localStorage.setItem(KEY, text)
    const { result } = setup()
    expect(result.current.scans).toEqual([])
    expect(result.current.problem).toContain('could not be read')
    expect(localStorage.getItem(KEY)).toBe(text)
  })
  it('drops only invalid stored entries and says how many', () => {
    const good = {
      id: 'my-1',
      name: 'Good',
      description: '',
      condition: cmp(1),
      createdAt: '2026-01-01T00:00:00.000Z',
      updatedAt: '2026-01-01T00:00:00.000Z',
    }
    localStorage.setItem(
      KEY,
      JSON.stringify({
        version: 1,
        scans: [good, { ...good, id: 'my-2', condition: { type: 'x' } }, 5, { ...good, id: 7 }],
      }),
    )
    const { result } = setup()
    expect(result.current.scans.map((s) => s.id)).toEqual(['my-1'])
    expect(result.current.problem).toContain('3')
  })
  it('keeps the list in memory and reports a failed write once', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    const { result } = setup()
    act(() => {
      result.current.add('A', '', cmp(1))
    })
    const problem = result.current.problem
    expect(result.current.scans).toHaveLength(1)
    expect(problem).toContain('full')
    act(() => {
      result.current.add('B', '', cmp(2))
    })
    expect(result.current.scans).toHaveLength(2)
    expect(result.current.problem).toBe(problem)
  })
  it('gives a stable list between renders and follows another tab', () => {
    const { result, rerender } = setup()
    const first = result.current.scans
    rerender()
    expect(result.current.scans).toBe(first)
    const other = {
      id: 'my-9',
      name: 'Other',
      description: '',
      condition: cmp(9),
      createdAt: '2026-01-01T00:00:00.000Z',
      updatedAt: '2026-01-01T00:00:00.000Z',
    }
    act(() => {
      localStorage.setItem(KEY, JSON.stringify({ version: 1, scans: [other] }))
      window.dispatchEvent(new StorageEvent('storage', { key: KEY, storageArea: localStorage }))
    })
    expect(result.current.scans.map((s) => s.name)).toEqual(['Other'])
  })

  it('does not overwrite scans from another version', () => {
    const text = JSON.stringify({ version: 2, scans: [] })
    localStorage.setItem(KEY, text)
    const { result } = setup()
    act(() => {
      result.current.add('A', '', cmp(1))
    })
    expect(result.current.scans).toHaveLength(1)
    expect(result.current.problem).toContain('different version')
    expect(localStorage.getItem(KEY)).toBe(text)
  })
  it('clears the corrupt-read notice after the first save', () => {
    localStorage.setItem(KEY, '{broken')
    const { result } = setup()
    act(() => {
      result.current.add('A', '', cmp(1))
    })
    expect(result.current.problem).toBeNull()
  })
  it('does not throw for 200,000-deep JSON, in an import or in storage', () => {
    const deep = '['.repeat(200_000) + ']'.repeat(200_000)
    localStorage.setItem(KEY, deep)
    const { result } = setup()
    expect(result.current.scans).toEqual([])
    let outcome: ReturnType<typeof result.current.importJson> | undefined
    act(() => {
      outcome = result.current.importJson(deep)
    })
    expect(outcome?.ok).toBe(false)
    expect(result.current.scans).toEqual([])
    expect(localStorage.getItem(KEY)).toBe(deep)
  })
  it("keeps another tab's scans when it wrote while nothing was subscribed", () => {
    const first = setup()
    act(() => {
      first.result.current.add('Mine', '', cmp(1))
    })
    first.unmount()
    const other = {
      id: 'my-other',
      name: 'Other',
      description: '',
      condition: cmp(9),
      createdAt: '2026-01-01T00:00:00.000Z',
      updatedAt: '2026-01-01T00:00:00.000Z',
    }
    const stored = JSON.parse(localStorage.getItem(KEY) ?? '') as { scans: unknown[] }
    localStorage.setItem(KEY, JSON.stringify({ version: 1, scans: [...stored.scans, other] }))
    const second = setup()
    act(() => {
      second.result.current.add('Later', '', cmp(2))
    })
    expect(second.result.current.scans.map((s) => s.name)).toEqual(['Mine', 'Other', 'Later'])
  })
})

describe('limits and no-ops', () => {
  it('update refuses a long name or description and a no-op without writing', () => {
    const { result } = setup()
    let scan = result.current.scans[0] as MyScan
    act(() => {
      scan = result.current.add('A', 'd', cmp(1))
    })
    const before = localStorage.getItem(KEY)
    const outcomes: unknown[] = []
    act(() => {
      outcomes.push(result.current.update(scan.id, { name: 'n'.repeat(101) }))
      outcomes.push(result.current.update(scan.id, { description: 'd'.repeat(501) }))
      outcomes.push(result.current.update(scan.id, { name: 'A', condition: cmp(1) }))
    })
    expect(outcomes).toEqual([null, null, null])
    expect(result.current.scans[0]).toBe(scan)
    expect(localStorage.getItem(KEY)).toBe(before)
  })
  it('duplicate returns null for an unknown id', () => {
    const { result } = setup()
    let copy: MyScan | null = result.current.scans[0] as MyScan
    act(() => {
      copy = result.current.duplicate('my-none')
    })
    expect(copy).toBeNull()
  })
  it('refuses a backup of more than 500 scans', () => {
    const { result } = setup()
    const scans = Array.from({ length: 501 }, () => ({
      name: 's',
      description: '',
      condition: cmp(1),
    }))
    let outcome: ReturnType<typeof result.current.importJson> | undefined
    act(() => {
      outcome = result.current.importJson(JSON.stringify({ version: 1, scans }))
    })
    expect(outcome?.ok).toBe(false)
    expect(outcome && !outcome.ok && outcome.message).toContain('500')
    expect(result.current.scans).toEqual([])
  })

  it('keeps unsaved scans across an unmount and remount after a failed write', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    const first = setup()
    act(() => {
      first.result.current.add('Unsaved', '', cmp(1))
    })
    first.unmount()
    const second = setup()
    expect(second.result.current.scans.map((s) => s.name)).toEqual(['Unsaved'])
  })
  it('keeps unsaved scans across a remount in the version-locked mode', () => {
    localStorage.setItem(KEY, JSON.stringify({ version: 2, scans: [] }))
    const first = setup()
    act(() => {
      first.result.current.add('Unsaved', '', cmp(1))
    })
    first.unmount()
    const second = setup()
    expect(second.result.current.scans.map((s) => s.name)).toEqual(['Unsaved'])
  })
})

describe('strategyJson', () => {
  it('writes the strategy-file shape for a library scan', () => {
    const text = strategyJson({ name: 'L', description: 'd', condition: cmp(1) })
    expect(JSON.parse(text)).toEqual({ name: 'L', description: 'd', entry: { condition: cmp(1) } })
    expect(text).toContain('\n  "name"')
  })
})

describe('copy of unreadable data', () => {
  it('keeps corrupt text under .broken when the first save happens', () => {
    localStorage.setItem(KEY, '{broken')
    const { result } = setup()
    act(() => {
      result.current.add('A', '', cmp(1))
    })
    expect(localStorage.getItem(`${KEY}.broken`)).toBe('{broken')
  })
})

describe('import count', () => {
  it('reports how many scans were added', () => {
    const { result } = setup()
    const one = { name: 'A', entry: { condition: cmp(1) } }
    let r: ReturnType<typeof result.current.importJson> | undefined
    act(() => {
      r = result.current.importJson(JSON.stringify(one))
    })
    expect(r).toMatchObject({ ok: true, count: 1 })
    act(() => {
      r = result.current.importJson(JSON.stringify({ version: 1, scans: [one, one, one] }))
    })
    expect(r).toMatchObject({ ok: true, count: 3 })
  })
})

describe('duplicate ids and long names', () => {
  it('keeps the first of two stored scans with the same id and counts the other as dropped', () => {
    const entry = (name: string) => ({
      id: 'my-1',
      name,
      description: '',
      condition: cmp(1),
      createdAt: '2026-01-01T00:00:00.000Z',
      updatedAt: '2026-01-01T00:00:00.000Z',
    })
    localStorage.setItem(
      KEY,
      JSON.stringify({ version: 1, scans: [entry('First'), entry('Second')] }),
    )
    const { result } = setup()
    expect(result.current.scans.map((s) => s.name)).toEqual(['First'])
    expect(result.current.problem).toContain('1 saved entry was not valid')
    act(() => {
      result.current.add('New', '', cmp(2))
    })
    expect(localStorage.getItem(`${KEY}.broken`)).toContain('Second')
  })
  it('does not cut an emoji in half when a copy name is shortened', () => {
    const { result } = setup()
    const name = `${'a'.repeat(91)}😀😀😀😀😀`
    let id = ''
    act(() => {
      id = result.current.add(name, '', cmp(1)).id
    })
    let copy: MyScan | null = null
    act(() => {
      copy = result.current.duplicate(id)
    })
    const copied = (copy as MyScan | null)?.name ?? ''
    expect(copied.length).toBeLessThanOrEqual(100)
    expect(copied).not.toMatch(/[\ud800-\udbff]$/)
    expect(copied.startsWith('Copy of ')).toBe(true)
    expect(copied).toBe(`Copy of ${'a'.repeat(91)}`)
  })
})
