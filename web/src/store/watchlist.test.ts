import { act, renderHook } from '@testing-library/react'
import {
  __resetForTests,
  replaceWatchlist,
  setWatchlistSync,
  useWatchlist,
} from './watchlist'

beforeEach(() => {
  localStorage.clear()
  __resetForTests()
})
afterEach(() => {
  vi.restoreAllMocks()
})

describe('useWatchlist', () => {
  it('upper-cases, trims, de-duplicates and keeps insertion order', () => {
    const { result } = renderHook(() => useWatchlist())
    act(() => {
      result.current.toggle(' tcs ')
      result.current.toggle('infy')
      result.current.toggle('TCS') // present: removes
      result.current.toggle('Tcs')
    })
    expect(result.current.symbols).toEqual(['INFY', 'TCS'])
    expect(result.current.has('tcs')).toBe(true)
    expect(result.current.has('RELIANCE')).toBe(false)
  })
  it('ignores an empty symbol', () => {
    const { result } = renderHook(() => useWatchlist())
    act(() => {
      result.current.toggle('   ')
    })
    expect(result.current.symbols).toEqual([])
  })
  it('caps at 200 and says so', () => {
    const { result } = renderHook(() => useWatchlist())
    act(() => {
      for (let i = 0; i < 200; i += 1) result.current.toggle(`S${String(i)}`)
    })
    expect(result.current.symbols).toHaveLength(200)
    expect(result.current.problem).toBeNull()
    act(() => {
      result.current.toggle('EXTRA')
    })
    expect(result.current.symbols).toHaveLength(200)
    expect(result.current.has('EXTRA')).toBe(false)
    expect(result.current.problem).toBe('The watchlist is full (200).')
    act(() => {
      result.current.toggle('S0') // removing still works when full
    })
    expect(result.current.symbols).toHaveLength(199)
  })
  it('persists and reloads', () => {
    const first = renderHook(() => useWatchlist())
    act(() => {
      first.result.current.toggle('abc')
    })
    expect(JSON.parse(localStorage.getItem('nse.watchlist.v1') ?? '')).toEqual({
      version: 1,
      symbols: ['ABC'],
    })
    first.unmount()
    __resetForTests()
    const second = renderHook(() => useWatchlist())
    expect(second.result.current.symbols).toEqual(['ABC'])
  })
  it('clears the list', () => {
    const { result } = renderHook(() => useWatchlist())
    act(() => {
      result.current.toggle('a')
      result.current.clear()
    })
    expect(result.current.symbols).toEqual([])
  })
  it('keeps the list in memory and reports a failed write once', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    const { result } = renderHook(() => useWatchlist())
    act(() => {
      result.current.toggle('a')
    })
    const problem = result.current.problem
    expect(problem).not.toBeNull()
    act(() => {
      result.current.toggle('b')
    })
    expect(result.current.symbols).toEqual(['A', 'B'])
    expect(result.current.problem).toBe(problem)
  })
  it('reports a corrupt stored list and starts empty', () => {
    localStorage.setItem('nse.watchlist.v1', 'garbage')
    const { result } = renderHook(() => useWatchlist())
    expect(result.current.symbols).toEqual([])
    expect(result.current.problem).toContain('could not be read')
  })
  it('drops non-string and duplicate stored symbols', () => {
    localStorage.setItem(
      'nse.watchlist.v1',
      JSON.stringify({ version: 1, symbols: ['a', 'A', 3, 'b'] }),
    )
    const { result } = renderHook(() => useWatchlist())
    expect(result.current.symbols).toEqual(['A', 'B'])
  })
  it('follows another tab', () => {
    const { result } = renderHook(() => useWatchlist())
    act(() => {
      localStorage.setItem('nse.watchlist.v1', JSON.stringify({ version: 1, symbols: ['Z'] }))
      window.dispatchEvent(
        new StorageEvent('storage', { key: 'nse.watchlist.v1', storageArea: localStorage }),
      )
    })
    expect(result.current.symbols).toEqual(['Z'])
  })
  it('clears the "full" message after a removal', () => {
    const { result } = renderHook(() => useWatchlist())
    act(() => {
      for (let i = 0; i < 200; i += 1) result.current.toggle(`S${String(i)}`)
      result.current.toggle('EXTRA')
    })
    expect(result.current.problem).toBe('The watchlist is full (200).')
    act(() => {
      result.current.toggle('S0')
    })
    expect(result.current.problem).toBeNull()
  })
  it('does not overwrite a list from another version', () => {
    const text = JSON.stringify({ version: 3, symbols: ['A'] })
    localStorage.setItem('nse.watchlist.v1', text)
    const { result } = renderHook(() => useWatchlist())
    act(() => {
      result.current.toggle('b')
    })
    expect(result.current.symbols).toEqual(['B'])
    expect(result.current.problem).toContain('different version')
    expect(localStorage.getItem('nse.watchlist.v1')).toBe(text)
  })
  it('keeps unsaved symbols across an unmount and remount after a failed write', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    const first = renderHook(() => useWatchlist())
    act(() => {
      first.result.current.toggle('abc')
    })
    first.unmount()
    const second = renderHook(() => useWatchlist())
    expect(second.result.current.symbols).toEqual(['ABC'])
  })
})

describe('copy of unreadable data', () => {
  it('keeps corrupt text under .broken when the first save happens', () => {
    localStorage.setItem('nse.watchlist.v1', '{broken')
    const { result } = renderHook(() => useWatchlist())
    act(() => {
      result.current.toggle('TCS')
    })
    expect(localStorage.getItem('nse.watchlist.v1.broken')).toBe('{broken')
  })

  it('remove takes a symbol out and never adds one', () => {
    const { result } = renderHook(() => useWatchlist())
    act(() => {
      result.current.toggle('TCS')
      result.current.toggle('INFY')
      result.current.remove(' tcs ')
      result.current.remove('NOPE')
    })
    expect(result.current.symbols).toEqual(['INFY'])
  })

  it('calls sync handlers on toggle, remove, and clear without echoing replaceWatchlist', () => {
    const add = vi.fn()
    const remove = vi.fn()
    const clear = vi.fn()
    const { result } = renderHook(() => useWatchlist())
    expect(result.current.synced).toBe(false)

    act(() => {
      setWatchlistSync({ add, remove, clear })
    })
    expect(result.current.synced).toBe(true)

    act(() => {
      replaceWatchlist(['infy', 'TCS', 'infy'])
    })
    expect(result.current.symbols).toEqual(['INFY', 'TCS'])
    expect(add).not.toHaveBeenCalled()

    act(() => {
      result.current.toggle('rel')
      result.current.toggle('tcs')
      result.current.remove('missing')
      result.current.remove('infy')
      result.current.clear()
    })
    expect(add).toHaveBeenCalledWith('REL')
    expect(remove).toHaveBeenCalledWith('TCS')
    expect(remove).toHaveBeenCalledWith('INFY')
    expect(remove).toHaveBeenCalledTimes(2)
    expect(clear).toHaveBeenCalledWith(['REL'])
  })
})
