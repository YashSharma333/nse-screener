import { createListStore, readJson, writeJson } from './storage'

const KEY = 'nse.test.v1'
const keep = (v: unknown) => (Array.isArray(v) ? v : null)
const asList = (v: unknown) => {
  const list = (v as { items?: unknown }).items
  return Array.isArray(list) ? list : null
}

afterEach(() => {
  vi.restoreAllMocks()
  localStorage.clear()
})

describe('readJson', () => {
  it('returns null without a problem when nothing is stored', () => {
    expect(readJson(KEY, asList)).toEqual({ value: null })
  })
  it('reads a version 1 value', () => {
    localStorage.setItem(KEY, JSON.stringify({ version: 1, items: [1, 2] }))
    expect(readJson(KEY, asList)).toEqual({ value: [1, 2] })
  })
  it('reports corrupt JSON and leaves the text alone', () => {
    localStorage.setItem(KEY, '{nope')
    const result = readJson(KEY, asList)
    expect(result.value).toBeNull()
    expect(result.problem).toContain('could not be read')
    expect(localStorage.getItem(KEY)).toBe('{nope')
  })
  it.each([2, 0])('refuses version %s and leaves the text alone', (version) => {
    const text = JSON.stringify({ version, items: [1] })
    localStorage.setItem(KEY, text)
    const result = readJson(KEY, asList)
    expect(result.value).toBeNull()
    expect(result.problem).toContain('could not be read')
    expect(localStorage.getItem(KEY)).toBe(text)
  })
  it('reports a value the validator refuses', () => {
    localStorage.setItem(KEY, JSON.stringify({ version: 1, other: 1 }))
    expect(readJson(KEY, asList).problem).toContain('could not be read')
  })
  it('does not throw when getItem throws', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new DOMException('blocked', 'SecurityError')
    })
    const result = readJson(KEY, keep)
    expect(result.value).toBeNull()
    expect(result.problem).toContain('could not be read')
  })
})

describe('writeJson', () => {
  it('writes the value', () => {
    expect(writeJson(KEY, { version: 1, items: [] })).toEqual({ ok: true })
    expect(localStorage.getItem(KEY)).toBe('{"version":1,"items":[]}')
  })
  it('returns a problem when the quota is exceeded', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    const result = writeJson(KEY, { version: 1 })
    expect(result.ok).toBe(false)
    expect(result.problem).toContain('full')
  })
})

describe('createListStore', () => {
  const make = () =>
    createListStore<number>({
      key: KEY,
      field: 'items',
      what: 'numbers',
      lockedMessage: 'locked',
      parse: (raw) => ({
        items: raw.filter((x): x is number => typeof x === 'number'),
        dropped: 0,
      }),
    })

  it('keeps the snapshot stable until something changes', () => {
    const store = make()
    expect(store.getSnapshot()).toBe(store.getSnapshot())
    store.mutate((items) => ({ items: [...items, 1] }))
    const after = store.getSnapshot()
    expect(after.items).toEqual([1])
    expect(store.getSnapshot()).toBe(after)
  })
  it('keeps the list in memory and reports a failed write once', () => {
    const store = make()
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    store.mutate(() => ({ items: [1] }))
    const first = store.getSnapshot()
    expect(first.items).toEqual([1])
    expect(first.problem).toContain('full')
    store.mutate(() => ({ items: [1, 2] }))
    expect(store.getSnapshot().items).toEqual([1, 2])
    expect(store.getSnapshot().problem).toBe(first.problem)
  })
  it('starts empty with a problem on a bad version and keeps the stored text', () => {
    const text = JSON.stringify({ version: 2, items: [1] })
    localStorage.setItem(KEY, text)
    const store = make()
    expect(store.getSnapshot().items).toEqual([])
    expect(store.getSnapshot().problem).toContain('could not be read')
    expect(localStorage.getItem(KEY)).toBe(text)
  })
  it('overwrites a corrupt value once the user saves something', () => {
    localStorage.setItem(KEY, '{nope')
    const store = make()
    expect(store.getSnapshot().items).toEqual([])
    store.mutate(() => ({ items: [7] }))
    expect(JSON.parse(localStorage.getItem(KEY) ?? '')).toEqual({ version: 1, items: [7] })
  })
  it('follows a storage event from another tab and notifies', () => {
    const store = make()
    const listener = vi.fn()
    const off = store.subscribe(listener)
    localStorage.setItem(KEY, JSON.stringify({ version: 1, items: [4, 5] }))
    window.dispatchEvent(new StorageEvent('storage', { key: KEY, storageArea: localStorage }))
    expect(store.getSnapshot().items).toEqual([4, 5])
    expect(listener).toHaveBeenCalled()
    off()
  })
  it('ignores storage events for other keys', () => {
    const store = make()
    const before = store.getSnapshot()
    const off = store.subscribe(() => undefined)
    window.dispatchEvent(new StorageEvent('storage', { key: 'other', storageArea: localStorage }))
    expect(store.getSnapshot()).toBe(before)
    off()
  })
  it('reset forgets memory so the next read loads from storage', () => {
    const store = make()
    store.mutate(() => ({ items: [1] }))
    localStorage.clear()
    store.reset()
    expect(store.getSnapshot().items).toEqual([])
  })

  it('ignores storage events from another storage area', () => {
    const store = make()
    const before = store.getSnapshot()
    const off = store.subscribe(() => undefined)
    window.dispatchEvent(new StorageEvent('storage', { key: KEY, storageArea: sessionStorage }))
    expect(store.getSnapshot()).toBe(before)
    off()
  })
  it("keeps another tab's entries when it wrote while nothing was subscribed", () => {
    const store = make()
    const off = store.subscribe(() => undefined)
    store.mutate(() => ({ items: [1] }))
    off()
    localStorage.setItem(KEY, JSON.stringify({ version: 1, items: [1, 2] }))
    store.mutate((items) => ({ items: [...items, 3] }))
    expect(store.getSnapshot().items).toEqual([1, 2, 3])
  })
  it('re-reads before a change when another tab wrote while still subscribed', () => {
    const store = make()
    const off = store.subscribe(() => undefined)
    store.mutate(() => ({ items: [1] }))
    localStorage.setItem(KEY, JSON.stringify({ version: 1, items: [1, 9] })) // no event delivered
    store.mutate((items) => ({ items: [...items, 3] }))
    expect(store.getSnapshot().items).toEqual([1, 9, 3])
    off()
  })
  it('clears a write problem after a later good write and does not repeat it before', () => {
    const store = make()
    const spy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    store.mutate(() => ({ items: [1] }))
    expect(store.getSnapshot().problem).toContain('full')
    spy.mockRestore()
    store.mutate(() => ({ items: [1, 2] }))
    expect(store.getSnapshot().problem).toBeNull()
    expect(JSON.parse(localStorage.getItem(KEY) ?? '')).toEqual({ version: 1, items: [1, 2] })
  })
  it('clears the corrupt-read notice after the first save', () => {
    localStorage.setItem(KEY, '{nope')
    const store = make()
    expect(store.getSnapshot().problem).toContain('could not be read')
    store.mutate(() => ({ items: [1] }))
    expect(store.getSnapshot().problem).toBeNull()
  })
  it('clears a mutation problem on the next mutation without one', () => {
    const store = make()
    store.mutate((items) => ({ items: [...items], problem: 'full list' }))
    expect(store.getSnapshot().problem).toBe('full list')
    store.mutate(() => ({ items: [] }))
    expect(store.getSnapshot().problem).toBeNull()
  })
  it('never overwrites a value from another version: memory only, with a message', () => {
    const text = JSON.stringify({ version: 2, items: [1] })
    localStorage.setItem(KEY, text)
    const store = make()
    store.mutate(() => ({ items: [5] }))
    expect(store.getSnapshot().items).toEqual([5])
    expect(store.getSnapshot().problem).toBe('locked')
    expect(localStorage.getItem(KEY)).toBe(text)
  })
  it('does not throw for absurdly deep stored JSON', () => {
    localStorage.setItem(KEY, '['.repeat(200_000) + ']'.repeat(200_000))
    const store = make()
    expect(store.getSnapshot().items).toEqual([])
    expect(store.getSnapshot().problem).toContain('could not be read')
  })
  it('does not throw when the validator throws', () => {
    localStorage.setItem(KEY, JSON.stringify({ version: 1, items: [] }))
    const result = readJson(KEY, () => {
      throw new RangeError('deep')
    })
    expect(result.value).toBeNull()
    expect(result.problem).toContain('could not be read')
  })
})

describe('keeping a copy of unreadable data', () => {
  const BROKEN = `${KEY}.broken`
  const make = (dropOdd = false) =>
    createListStore<number>({
      key: KEY,
      field: 'items',
      what: 'numbers',
      lockedMessage: 'locked',
      parse: (raw) => {
        const items = raw.filter((x): x is number => typeof x === 'number')
        return { items, dropped: dropOdd ? raw.length - items.length : 0 }
      },
    })

  it('copies corrupt text to .broken before the first save', () => {
    localStorage.setItem(KEY, '{nope')
    const store = make()
    expect(store.getSnapshot().problem).toContain('copy of the unreadable data')
    expect(localStorage.getItem(BROKEN)).toBeNull()
    store.mutate(() => ({ items: [7] }))
    expect(localStorage.getItem(BROKEN)).toBe('{nope')
    expect(JSON.parse(localStorage.getItem(KEY) ?? '')).toEqual({ version: 1, items: [7] })
  })
  it('copies the original text when entries were dropped', () => {
    const text = JSON.stringify({ version: 1, items: [1, 'bad', 2] })
    localStorage.setItem(KEY, text)
    const store = make(true)
    expect(store.getSnapshot().items).toEqual([1, 2])
    store.mutate((items) => ({ items: [...items, 3] }))
    expect(localStorage.getItem(BROKEN)).toBe(text)
  })
  it('keeps the first copy on later saves and later loads', () => {
    localStorage.setItem(KEY, '{first')
    const store = make()
    store.mutate(() => ({ items: [1] }))
    store.mutate(() => ({ items: [2] }))
    expect(localStorage.getItem(BROKEN)).toBe('{first')
    localStorage.setItem(KEY, '{second')
    store.reset()
    store.mutate(() => ({ items: [3] }))
    expect(localStorage.getItem(BROKEN)).toBe('{first')
  })
  it('does not copy anything for good data or a newer version', () => {
    localStorage.setItem(KEY, JSON.stringify({ version: 2, items: [] }))
    const store = make()
    store.mutate(() => ({ items: [1] }))
    expect(localStorage.getItem(BROKEN)).toBeNull()
  })
  it('still saves when the copy cannot be written', () => {
    localStorage.setItem(KEY, '{nope')
    const store = make()
    const real = Storage.prototype.setItem
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(function (
      this: Storage,
      k: string,
      v: string,
    ) {
      if (k === BROKEN) throw new DOMException('full', 'QuotaExceededError')
      real.call(this, k, v)
    })
    store.mutate(() => ({ items: [9] }))
    expect(JSON.parse(localStorage.getItem(KEY) ?? '')).toEqual({ version: 1, items: [9] })
    expect(localStorage.getItem(BROKEN)).toBeNull()
  })
})
