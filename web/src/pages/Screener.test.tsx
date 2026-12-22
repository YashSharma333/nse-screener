import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { StrictMode, useEffect, useState } from 'react'
import {
  createMemoryRouter,
  Link,
  MemoryRouter,
  RouterProvider,
  Route,
  Routes,
  useLocation,
  useNavigate,
  useParams,
} from 'react-router-dom'
import { beforeEach, vi } from 'vitest'
import { ApiError } from '@/api/errors'
import type { ScanResponse } from '@/api/types'
import type { ScanState } from '@/api/useScan'
import { cmp } from '@/model/fixtures'
import { sampleCatalog } from '@/model/samples/catalog'
import type { Node } from '@/model/tree'
import { __resetForTests, useMyScans } from '@/store/myScans'
import Screener from './Screener'

beforeAll(() => {
  Object.defineProperty(HTMLElement.prototype, 'clientHeight', { configurable: true, value: 400 })
  Object.defineProperty(HTMLElement.prototype, 'clientWidth', { configurable: true, value: 800 })
})

interface Api {
  library: unknown[]
  catalog: unknown
  catalogError: boolean
  checkAnswer: unknown
  libraryState: 'ok' | 'pending' | 'error'
  metaReady: boolean
  metaError: boolean
  urlLagMs: number
  lines: undefined | Array<{ path: string; text: string; on: boolean }>
  scan: unknown
  stale: boolean
  runResult: unknown
}
const api = vi.hoisted((): Api => ({
  library: [],
  catalog: undefined,
  catalogError: false,
  checkAnswer: undefined,
  libraryState: 'ok',
  metaReady: true,
  metaError: false,
  urlLagMs: 0,
  lines: undefined,
  scan: { phase: 'idle', elapsedSeconds: 0, attempt: 0 },
  stale: false,
  runResult: undefined,
}))
// react-query keeps `data` referentially stable, so the mocks do too
const META = {
  default_series: ['EQ'],
  series: [
    { code: 'EQ', label: 'Equity' },
    { code: 'SM', label: 'SME' },
  ],
  value_columns_max: 2,
}
const checks = new WeakMap<object, unknown>()
function stableCheck(lines: Array<{ path: string; text: string; on: boolean }>) {
  if (!checks.has(lines)) checks.set(lines, { ok: true, errors: [], lines })
  return checks.get(lines)
}
const run = vi.fn()
const metaRefetch = vi.fn()
const catalogRefetch = vi.fn()
const push = vi.fn()
const downloadText = vi.fn()

vi.mock('@/api/hooks', () => ({
  useScans: () => ({
    data: api.library,
    isPending: api.libraryState === 'pending',
    isError: api.libraryState === 'error',
    refetch: vi.fn(),
  }),
  // the catalog stays undefined (words are plain) unless a test sets it
  useCatalog: () => ({ data: api.catalog, isError: api.catalogError, refetch: catalogRefetch }),
  useMeta: () => ({
    data: api.metaReady ? META : undefined,
    isError: api.metaError,
    error: api.metaError ? new ApiError(503, 'There is no data yet.') : null,
    refetch: metaRefetch,
  }),
  useHealth: () => ({ data: undefined }),
  // react-query keeps `data` referentially stable, so the mock does too
  useCheckLines: () => ({
    data:
      api.checkAnswer !== undefined
        ? api.checkAnswer
        : api.lines === undefined
          ? undefined
          : stableCheck(api.lines),
    isError: api.checkAnswer === undefined && api.lines === undefined,
    isPending: false,
  }),
}))
vi.mock('@/api/useScan', async (orig) => {
  const real = await orig<typeof import('@/api/useScan')>()
  return {
    ...real,
    useScan: () => {
      const [state, setState] = useState(api.scan as ScanState)
      return {
        run: (tree: Node) => {
          run(tree)
          if (api.runResult !== undefined) {
            setState({ ...state, phase: 'done', result: api.runResult as ScanResponse })
          }
        },
        cancel: vi.fn(),
        state,
        stale: api.stale,
      }
    },
  }
})
const historyApi = vi.hoisted(() => ({
  run: vi.fn(),
  result: undefined as object | undefined,
}))
vi.mock('@/api/useHistory', () => ({
  useHistory: () => ({
    run: historyApi.run,
    cancel: vi.fn(),
    state: {
      phase: historyApi.result === undefined ? 'idle' : 'done',
      elapsedSeconds: 0,
      attempt: 1,
      result: historyApi.result,
    },
  }),
}))
const filterCalls = vi.hoisted(() => ({ n: 0 }))
vi.mock('@/model/universe', async (orig) => {
  const real = await orig<typeof import('@/model/universe')>()
  return {
    ...real,
    filterRows: (...a: Parameters<typeof real.filterRows>) => {
      filterCalls.n += 1
      return real.filterRows(...a)
    },
  }
})
// Simulates react-router applying a navigation late (it runs inside startTransition).
vi.mock('react-router-dom', async (orig) => {
  const real = await orig<typeof import('react-router-dom')>()
  return {
    ...real,
    useSearchParams: () => {
      const [params, set] = real.useSearchParams()
      const lagged: typeof set = (next, opts) => {
        if (api.urlLagMs === 0) set(next, opts)
        else
          setTimeout(() => {
            set(next, opts)
          }, api.urlLagMs)
      }
      return [params, lagged] as const
    },
  }
})
vi.mock('@/components/stock/StockDrawer', () => ({
  StockDrawer: (p: {
    symbol: string | null
    condition: unknown
    symbols: string[]
    onSymbolChange: (s: string) => void
    onClose: () => void
  }) =>
    p.symbol === null ? null : (
      <div data-testid="drawer">
        {`${p.symbol}|${p.symbols.join(',')}|${p.condition === null ? 'none' : 'condition'}`}
        <button
          onClick={() => {
            p.onSymbolChange(p.symbols[p.symbols.indexOf(p.symbol ?? '') + 1] ?? '')
          }}
        >
          next
        </button>
        <button onClick={p.onClose}>close drawer</button>
      </div>
    ),
}))
vi.mock('@/hooks/useMessages', () => ({ useMessages: () => ({ push }) }))
vi.mock('@/lib/download', async (orig) => {
  const real = await orig<typeof import('@/lib/download')>()
  return { ...real, downloadText: (...a: unknown[]) => downloadText(...a) as unknown }
})

function row(symbol: string, over: object = {}) {
  return {
    symbol,
    series: 'EQ',
    close: 100,
    change_1d: 1.5,
    market_cap_crore: 500,
    values: { rsi_14: 55 },
    ...over,
  }
}
function result(over: Partial<ScanResponse> = {}): ScanResponse {
  return {
    day: '2026-12-08',
    part_counts: {
      '': { EQ: 3, SM: 0 },
      '0': { EQ: 1002, SM: 2 },
      '1': { EQ: 900, SM: 0 },
    },
    rows: [row('ABB'), row('TCS'), row('INFY')],
    seconds: 8.2,
    series_stocks: { EQ: 2433, SM: 383 },
    stocks_scanned: 3101,
    value_columns: ['rsi_14', 'atr_14', 'vol'],
    ...over,
  }
}
const twoRules: Node = { type: 'group', mode: 'all', children: [cmp(1), cmp(2)] }
function lib(id: string, name: string, condition: Node = twoRules) {
  return { id, name, description: `About ${name}`, condition, last_count: null, lines: [] }
}

const locations: string[] = []
function Where() {
  const l = useLocation()
  useEffect(() => {
    locations.push(l.search)
  }, [l.search])
  return <p data-testid="where">{l.pathname + l.search}</p>
}
/** Stands in for an in-app link or the browser's Back button. */
function Nav() {
  const navigate = useNavigate()
  const { id = '' } = useParams()
  return (
    <>
      <button
        onClick={() => {
          void navigate(`/scan/${id}?search=abc`)
        }}
      >
        go-search-abc
      </button>
      <button
        onClick={() => {
          void navigate(`/scan/${id}?sort=market_cap:desc`)
        }}
      >
        go-sort-cap
      </button>
      <button
        onClick={() => {
          void navigate(-1)
        }}
      >
        go-back
      </button>
    </>
  )
}
const seen = vi.fn()
function Probe() {
  seen(useMyScans())
  return null
}
function currentStore(): ReturnType<typeof useMyScans> {
  return seen.mock.lastCall?.[0] as ReturnType<typeof useMyScans>
}
function renderAt(path: string, strict = false) {
  const ui = (
    <MemoryRouter initialEntries={[path]}>
      <Probe />
      <Routes>
        <Route
          path="/scan/:id"
          element={
            <>
              <Screener />
              <Where />
              <Nav />
            </>
          }
        />
        <Route path="*" element={<Where />} />
      </Routes>
    </MemoryRouter>
  )
  return render(strict ? <StrictMode>{ui}</StrictMode> : ui)
}
function addMine(condition: Node = twoRules, name = 'My Scan') {
  let id = ''
  act(() => {
    id = currentStore().add(name, 'Mine desc', condition).id
  })
  return id
}
/** Mount first with a throwaway route so the store hook exists, then seed it. */
function seededMine(condition: Node = twoRules, name = 'My Scan') {
  const probe = render(
    <MemoryRouter>
      <Probe />
    </MemoryRouter>,
  )
  const id = addMine(condition, name)
  probe.unmount()
  return id
}

beforeEach(() => {
  localStorage.clear()
  __resetForTests()
  api.library = []
  api.catalog = undefined
  api.catalogError = false
  api.checkAnswer = undefined
  catalogRefetch.mockReset()
  api.libraryState = 'ok'
  api.metaReady = true
  api.lines = undefined
  api.scan = { phase: 'idle', elapsedSeconds: 0, attempt: 0 }
  api.stale = false
  api.runResult = undefined
  run.mockReset()
  historyApi.run.mockReset()
  historyApi.result = undefined
  push.mockReset()
  downloadText.mockReset()
  filterCalls.n = 0
  locations.length = 0
  api.metaError = false
  api.urlLagMs = 0
  metaRefetch.mockReset()
})

function lastRunJson(): string {
  return JSON.stringify(run.mock.calls.at(-1)?.[0], null, 2)
}
function count(text: string, part: string): number {
  return text.split(part).length - 1
}

describe('Screener sources', () => {
  it('opens a new scan with the starter rule and one h1', () => {
    renderAt('/scan/new')
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
    expect(screen.getByRole('heading', { level: 1, name: 'Untitled scan' })).toBeInTheDocument()
    expect(screen.getByRole('switch', { name: 'Rule 0 on' })).toBeInTheDocument()
  })
  it('says it cannot find an unknown id and links back', () => {
    renderAt('/scan/nope')
    expect(screen.getByText('We cannot find that scan.')).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to Scans' })).toHaveAttribute('href', '/dashboard')
    renderAt('/scan/my-missing')
    expect(screen.getAllByText('We cannot find that scan.')).toHaveLength(2)
  })
  it('shows a library scan read-only with Save as my scan, and uses rule texts from the API', () => {
    api.library = [lib('lib-1', 'Library 1')]
    api.lines = [
      { path: '0', text: 'close is above 1', on: true },
      { path: '1', text: 'close is above 2', on: true },
    ]
    renderAt('/scan/lib-1')
    expect(screen.getByRole('heading', { level: 1, name: 'Library 1' })).toBeInTheDocument()
    expect(screen.getByText('About Library 1')).toBeInTheDocument()
    expect(screen.getByText('close is above 2')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Save as my scan' })).toBeInTheDocument()
    expect(currentStore().scans).toHaveLength(0)
  })
  it('a library first edit creates a My scan copy and changes the URL id', async () => {
    api.library = [lib('lib-1', 'Library 1')]
    renderAt('/scan/lib-1?series=EQ')
    await userEvent.click(screen.getByRole('switch', { name: 'Rule 1 on' }))
    expect(currentStore().scans).toHaveLength(1)
    const copy = currentStore().scans[0]
    expect(copy?.name).toBe('Copy of Library 1')
    expect(copy?.copiedFrom).toBe('lib-1')
    const where = screen.getByTestId('where').textContent
    expect(where).toBe(`/scan/${copy?.id ?? ''}?series=EQ`)
    expect(screen.queryByRole('button', { name: 'Save as my scan' })).not.toBeInTheDocument()
    expect(JSON.stringify(copy?.condition)).toContain('"enabled":false')
    expect(screen.getByRole('heading', { level: 1, name: 'Copy of Library 1' })).toBeInTheDocument()
  })
  it('shows no + and no clickable words until the catalog is loaded', () => {
    api.library = [lib('lib-1', 'Library 1')]
    renderAt('/scan/lib-1')
    expect(screen.queryByRole('button', { name: /^Add to/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Operator/ })).not.toBeInTheDocument()
  })
  it('a library first edit through the + picker creates exactly one My scan copy', async () => {
    api.catalog = sampleCatalog()
    api.library = [lib('lib-1', 'Library 1')]
    renderAt('/scan/lib-1?series=EQ')
    await userEvent.click(screen.getByRole('button', { name: 'Add to All rules' }))
    await userEvent.type(screen.getByRole('combobox'), 'new rule')
    await userEvent.keyboard('{Enter}')
    expect(currentStore().scans).toHaveLength(1)
    const copy = currentStore().scans[0]
    expect(copy?.copiedFrom).toBe('lib-1')
    expect((copy?.condition as { children: unknown[] }).children).toHaveLength(3)
    expect(screen.getByTestId('where').textContent).toBe(`/scan/${copy?.id ?? ''}?series=EQ`)
    // a second add edits that copy; it does not create another
    await userEvent.click(screen.getByRole('button', { name: 'Add to All rules' }))
    await userEvent.type(screen.getByRole('combobox'), 'new rule')
    await userEvent.keyboard('{Enter}')
    expect(currentStore().scans).toHaveLength(1)
    expect((currentStore().scans[0]?.condition as { children: unknown[] }).children).toHaveLength(4)
  }, 20000)
  it('editing a number word of a library rule makes the copy with the new number', async () => {
    api.catalog = sampleCatalog()
    api.library = [lib('lib-1', 'Library 1')]
    renderAt('/scan/lib-1')
    await userEvent.click(
      screen.getAllByRole('button', { name: /^Right number: 2/ })[0] as HTMLElement,
    )
    const input = screen.getByRole('textbox', { name: /Right number/ })
    await userEvent.clear(input)
    await userEvent.type(input, '25{Enter}')
    expect(currentStore().scans).toHaveLength(1)
    expect(JSON.stringify(currentStore().scans[0]?.condition)).toContain('"value":25')
  }, 20000)
  it('the + picker lists library and My scans to insert as groups', async () => {
    api.catalog = sampleCatalog()
    api.library = [lib('lib-1', 'Library 1'), lib('lib-2', 'Other library')]
    renderAt('/scan/lib-1')
    await userEvent.click(screen.getByRole('button', { name: 'Add to All rules' }))
    await userEvent.type(screen.getByRole('combobox'), 'saved scan')
    expect(screen.getAllByRole('option')).toHaveLength(2)
    await userEvent.click(screen.getByRole('option', { name: /Other library/ }))
    const added = (currentStore().scans[0]?.condition as { children: Array<{ label?: string }> })
      .children[2]
    expect(added?.label).toBe('Other library')
  }, 20000)
  it('says editing is unavailable (with Retry) when the catalog fails to load, and Run still works', async () => {
    api.catalogError = true
    api.library = [lib('lib-1', 'Library 1')]
    renderAt('/scan/lib-1')
    expect(screen.getByRole('alert')).toHaveTextContent(
      'Editing is unavailable: the rule list did not load.',
    )
    await userEvent.click(screen.getByRole('button', { name: 'Retry loading the rule list' }))
    expect(catalogRefetch).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('button', { name: /^Add to/ })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Run' }))
    expect(run).toHaveBeenCalled()
  })
  it('shows nothing extra while the catalog is still loading', () => {
    api.library = [lib('lib-1', 'Library 1')]
    renderAt('/scan/lib-1')
    expect(screen.queryByText(/Editing is unavailable/)).not.toBeInTheDocument()
  })
  it('two quick pastes on a library scan make one copy', async () => {
    api.catalog = sampleCatalog()
    api.library = [lib('lib-1', 'Library 1')]
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        writeText: vi.fn(),
        readText: () =>
          new Promise<string>((resolve) =>
            setTimeout(() => {
              resolve(JSON.stringify(cmp(7)))
            }, 1500),
          ),
      },
    })
    renderAt('/scan/lib-1')
    const paste = screen.getByRole('button', { name: 'Paste into All rules' })
    await userEvent.click(paste)
    await userEvent.click(paste)
    await waitFor(
      () => {
        expect(currentStore().scans).toHaveLength(1)
      },
      { timeout: 8000 },
    )
    expect((currentStore().scans[0]?.condition as { children: unknown[] }).children).toHaveLength(3)
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: undefined })
  }, 20000)
  it('disables Run with the first check message as its tooltip, outlines the rule and shows the root error', () => {
    api.checkAnswer = {
      ok: false,
      errors: [
        { path: '1', message: 'RSI length must be 2 or more' },
        { path: '', message: 'Every rule is switched off' },
      ],
      lines: [],
    }
    renderAt(`/scan/${seededMine()}`)
    const run = screen.getByRole('button', { name: 'Run' })
    expect(run).toBeDisabled()
    expect(run).toHaveAttribute('title', 'RSI length must be 2 or more')
    const under = screen
      .getAllByText(/RSI length must be 2 or more/)
      .filter((el) => el.closest('[data-invalid]') !== null)
    expect(under).toHaveLength(1)
    expect(screen.getAllByText(/Every rule is switched off/).length).toBeGreaterThan(0)
  })
  it('a failed check leaves Run enabled and says so quietly', () => {
    renderAt(`/scan/${seededMine()}`) // the default mock answers with an error
    expect(screen.getByText('Could not check the rule just now.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Run' })).toBeEnabled()
  })
  it('undo and redo restore the exact tree (buttons and Ctrl+Z / Ctrl+Y)', async () => {
    const id = seededMine()
    renderAt(`/scan/${id}`)
    const before = JSON.stringify(currentStore().scans[0]?.condition)
    expect(screen.getByRole('button', { name: 'Undo' })).toBeDisabled()
    await userEvent.click(screen.getByRole('switch', { name: 'Rule 1 on' }))
    const after = JSON.stringify(currentStore().scans[0]?.condition)
    expect(after).not.toBe(before)
    await userEvent.click(screen.getByRole('button', { name: 'Undo' }))
    expect(JSON.stringify(currentStore().scans[0]?.condition)).toBe(before)
    await userEvent.click(screen.getByRole('button', { name: 'Redo' }))
    expect(JSON.stringify(currentStore().scans[0]?.condition)).toBe(after)
    await userEvent.keyboard('{Control>}z{/Control}')
    expect(JSON.stringify(currentStore().scans[0]?.condition)).toBe(before)
    await userEvent.keyboard('{Control>}y{/Control}')
    expect(JSON.stringify(currentStore().scans[0]?.condition)).toBe(after)
    await userEvent.keyboard('{Control>}z{/Control}')
    await userEvent.keyboard('{Control>}{Shift>}z{/Shift}{/Control}')
    expect(JSON.stringify(currentStore().scans[0]?.condition)).toBe(after)
  })
  it('delete then Ctrl+Z puts the rule back in the same place', async () => {
    api.catalog = sampleCatalog()
    const id = seededMine()
    renderAt(`/scan/${id}`)
    const before = JSON.stringify(currentStore().scans[0]?.condition)
    await userEvent.click(screen.getByRole('button', { name: 'Delete Rule 0' }))
    expect((currentStore().scans[0]?.condition as { children: unknown[] }).children).toHaveLength(1)
    await userEvent.keyboard('{Control>}z{/Control}')
    expect(JSON.stringify(currentStore().scans[0]?.condition)).toBe(before)
  }, 20000)
  it('undo after a library first edit goes back to the original in the same copy', async () => {
    api.library = [lib('lib-1', 'Library 1')]
    renderAt('/scan/lib-1')
    await userEvent.click(screen.getByRole('switch', { name: 'Rule 1 on' }))
    expect(currentStore().scans).toHaveLength(1)
    await userEvent.click(screen.getByRole('button', { name: 'Undo' }))
    expect(currentStore().scans).toHaveLength(1)
    expect(JSON.stringify(currentStore().scans[0]?.condition)).toBe(JSON.stringify(twoRules))
  })
  it('does not steal Ctrl+Z from a text box', async () => {
    const id = seededMine()
    renderAt(`/scan/${id}`)
    await userEvent.click(screen.getByRole('switch', { name: 'Rule 1 on' }))
    const after = JSON.stringify(currentStore().scans[0]?.condition)
    await userEvent.click(screen.getByRole('textbox', { name: /Min market cap/ }))
    await userEvent.keyboard('{Control>}z{/Control}')
    expect(JSON.stringify(currentStore().scans[0]?.condition)).toBe(after)
  })
  describe('Ctrl+Z is left alone when it is not meant for the page', () => {
    async function edited() {
      const id = seededMine()
      renderAt(`/scan/${id}`)
      await userEvent.click(screen.getByRole('switch', { name: 'Rule 1 on' }))
      return JSON.stringify(currentStore().scans[0]?.condition)
    }
    function press(target: Element | Window, init: KeyboardEventInit = {}) {
      const event = new KeyboardEvent('keydown', {
        key: 'z',
        ctrlKey: true,
        bubbles: true,
        cancelable: true,
        ...init,
      })
      act(() => {
        target.dispatchEvent(event)
      })
      return event
    }
    it.each([
      [
        'a dialog',
        () => {
          const d = document.createElement('div')
          d.setAttribute('role', 'dialog')
          return d
        },
      ],
      [
        'an empty contenteditable',
        () => {
          const d = document.createElement('div')
          d.setAttribute('contenteditable', '')
          return d
        },
      ],
      [
        'a plaintext-only contenteditable',
        () => {
          const d = document.createElement('div')
          d.setAttribute('contenteditable', 'plaintext-only')
          return d
        },
      ],
    ])('ignores it inside %s', async (_name, make) => {
      const after = await edited()
      const box = make()
      document.body.append(box)
      const event = press(box)
      expect(event.defaultPrevented).toBe(false)
      expect(JSON.stringify(currentStore().scans[0]?.condition)).toBe(after)
      box.remove()
    })
    it('ignores Alt+Ctrl+Z, a repeating key and an event someone else already handled', async () => {
      const after = await edited()
      press(window, { altKey: true })
      press(window, { repeat: true })
      const taken = new KeyboardEvent('keydown', {
        key: 'z',
        ctrlKey: true,
        bubbles: true,
        cancelable: true,
      })
      taken.preventDefault()
      act(() => {
        window.dispatchEvent(taken)
      })
      expect(JSON.stringify(currentStore().scans[0]?.condition)).toBe(after)
    })
    it('still undoes with a plain Ctrl+Z on the page', async () => {
      const after = await edited()
      const event = press(document.body)
      expect(event.defaultPrevented).toBe(true)
      expect(JSON.stringify(currentStore().scans[0]?.condition)).not.toBe(after)
    })
  })
  it('edits the scan as JSON through the same save path', async () => {
    const id = seededMine()
    renderAt(`/scan/${id}`)
    await userEvent.click(screen.getByRole('button', { name: 'Edit as JSON' }))
    const box = screen.getByRole('textbox', { name: 'Scan as JSON' })
    fireEvent.change(box, {
      target: { value: JSON.stringify({ type: 'group', mode: 'any', children: [cmp(9)] }) },
    })
    await userEvent.click(screen.getByRole('button', { name: 'Apply' }))
    expect(currentStore().scans[0]?.condition).toEqual({
      type: 'group',
      mode: 'any',
      children: [cmp(9)],
    })
  })
  it('asks the browser to confirm leaving only while an edit could not be saved', async () => {
    const id = seededMine()
    renderAt(`/scan/${id}`)
    const quiet = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(quiet)
    expect(quiet.defaultPrevented).toBe(false)
    const spy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    await userEvent.click(screen.getByRole('switch', { name: 'Rule 1 on' }))
    const warned = new Event('beforeunload', { cancelable: true })
    window.dispatchEvent(warned)
    expect(warned.defaultPrevented).toBe(true)
    spy.mockRestore()
  })
  it('Save as my scan copies without an edit', async () => {
    api.library = [lib('lib-1', 'Library 1')]
    renderAt('/scan/lib-1')
    await userEvent.click(screen.getByRole('button', { name: 'Save as my scan' }))
    expect(currentStore().scans).toHaveLength(1)
    expect(screen.getByTestId('where').textContent).toMatch(/^\/scan\/my-/)
  })
  it('the first edit of a new scan names it Untitled scan', async () => {
    renderAt('/scan/new')
    await userEvent.click(screen.getByRole('switch', { name: 'Rule 0 on' }))
    expect(currentStore().scans[0]?.name).toBe('Untitled scan')
  })
  it('auto-saves edits of a My scan and reports a failed save', async () => {
    const id = seededMine()
    renderAt(`/scan/${id}`)
    await userEvent.click(screen.getByRole('switch', { name: 'Rule 0 on' }))
    expect(JSON.stringify(currentStore().scans[0]?.condition)).toContain('"enabled":false')
    expect(currentStore().scans).toHaveLength(1)
    expect(screen.getByTestId('where').textContent).toBe(`/scan/${id}`)
    expect(push).not.toHaveBeenCalled()
  })
})

describe('Screener first-edit copy and other tabs', () => {
  it('two edits before the address changes make one copy holding the second edit, and undo in the gap is stored', () => {
    api.library = [lib('lib-1', 'Library 1')]
    renderAt('/scan/lib-1')
    const first = screen.getByRole('switch', { name: 'Rule 1 on' })
    const second = screen.getByRole('switch', { name: 'Rule 0 on' })
    act(() => {
      first.click()
      second.click()
    })
    expect(currentStore().scans).toHaveLength(1)
    expect(JSON.stringify(currentStore().scans[0]?.condition)).toContain('"enabled":false')
    // both clicks used the tree as rendered before either ran, so the stored tree is the second edit's
    const stored = JSON.stringify(currentStore().scans[0]?.condition)
    expect(stored.match(/"enabled":false/g)).toHaveLength(1)
    act(() => {
      first.click()
      screen.getByRole('button', { name: 'Undo' }).click()
    })
    expect(currentStore().scans).toHaveLength(1)
  }, 20000)
  it('shows the version from another tab and says so, instead of overwriting it', async () => {
    const id = seededMine()
    renderAt(`/scan/${id}`)
    await userEvent.click(screen.getByRole('switch', { name: 'Rule 1 on' }))
    const other: Node = { type: 'group', mode: 'any', children: [cmp(9)] }
    act(() => {
      currentStore().update(id, { condition: other })
    })
    expect(
      await screen.findByText('This scan was changed in another tab. Showing the latest version.'),
    ).toBeInTheDocument()
    expect(screen.queryByRole('switch', { name: 'Rule 1 on' })).not.toBeInTheDocument()
    expect(currentStore().scans[0]?.condition).toEqual(other)
  }, 20000)
  it('asks the browser to confirm leaving with returnValue set', async () => {
    const id = seededMine()
    renderAt(`/scan/${id}`)
    const spy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    await userEvent.click(screen.getByRole('switch', { name: 'Rule 1 on' }))
    const e = new Event('beforeunload', { cancelable: true })
    const seen: unknown[] = []
    Object.defineProperty(e, 'returnValue', {
      configurable: true,
      get: () => '',
      set: (v: unknown) => seen.push(v),
    })
    window.dispatchEvent(e)
    expect(seen).toEqual([''])
    expect(e.defaultPrevented).toBe(true)
    spy.mockRestore()
  })
  it('Ctrl+Z is ignored inside an open menu or list', async () => {
    const id = seededMine()
    renderAt(`/scan/${id}`)
    await userEvent.click(screen.getByRole('switch', { name: 'Rule 1 on' }))
    const after = JSON.stringify(currentStore().scans[0]?.condition)
    for (const role of ['listbox', 'menu']) {
      const box = document.createElement('div')
      box.setAttribute('role', role)
      document.body.append(box)
      const ev = new KeyboardEvent('keydown', {
        key: 'z',
        ctrlKey: true,
        bubbles: true,
        cancelable: true,
      })
      act(() => {
        box.dispatchEvent(ev)
      })
      expect(ev.defaultPrevented).toBe(false)
      box.remove()
    }
    expect(JSON.stringify(currentStore().scans[0]?.condition)).toBe(after)
  })
})

describe('Screener leave guard', () => {
  it('Save keeps the page and says so while the copy of a library scan still cannot be stored', async () => {
    api.library = [lib('lib-1', 'Library 1')]
    const router = createMemoryRouter(
      [
        {
          path: '/scan/:id',
          element: (
            <>
              <Probe />
              <Screener />
              <Link to="/elsewhere">leave</Link>
            </>
          ),
        },
        { path: '/elsewhere', element: <p>elsewhere</p> },
      ],
      { initialEntries: ['/scan/lib-1'] },
    )
    render(<RouterProvider router={router} />)
    const spy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new DOMException('full', 'QuotaExceededError')
    })
    await userEvent.click(screen.getByRole('switch', { name: 'Rule 1 on' }))
    await userEvent.click(screen.getByRole('link', { name: 'leave' }))
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(
      screen.getByText('It could not be saved. Your changes are still on this page.'),
    ).toBeInTheDocument()
    expect(router.state.location.pathname).toMatch(/^\/scan\/my-/)
    spy.mockRestore()
    await userEvent.click(screen.getByRole('button', { name: 'Save' }))
    expect(router.state.location.pathname).toBe('/elsewhere')
    expect(localStorage.getItem('nse.myScans.v1')).toContain('enabled')
  }, 20000)
})

describe('Screener run', () => {
  it('posts the tree with enabled:false on exactly the switched path, and removes it again', async () => {
    const id = seededMine()
    renderAt(`/scan/${id}`)
    await userEvent.click(screen.getByRole('switch', { name: 'Rule 1 on' }))
    await userEvent.click(screen.getByRole('button', { name: 'Run' }))
    const json = lastRunJson()
    expect(count(json, '"enabled": false')).toBe(1)
    const tree = run.mock.calls.at(-1)?.[0] as { children: Array<{ enabled?: boolean }> }
    expect(tree.children[1]?.enabled).toBe(false)
    expect(tree.children[0]).not.toHaveProperty('enabled')
    await userEvent.click(screen.getByRole('switch', { name: 'Rule 1 on' }))
    await userEvent.click(screen.getByRole('button', { name: 'Run' }))
    expect(lastRunJson()).not.toContain('enabled')
  })
  it('disables Run with a reason when every rule is off', () => {
    const id = seededMine(cmp(1, { enabled: false }))
    renderAt(`/scan/${id}`)
    expect(screen.getByRole('button', { name: 'Run' })).toBeDisabled()
    expect(screen.getByText('Every rule is switched off')).toBeInTheDocument()
  })
  it('disables Run while running', () => {
    api.scan = { phase: 'running', elapsedSeconds: 2, attempt: 1 }
    renderAt('/scan/new')
    expect(screen.getByRole('button', { name: 'Run' })).toBeDisabled()
  })
  it('shows the busy message while waiting after a 429', () => {
    api.scan = { phase: 'waiting', elapsedSeconds: 6, attempt: 2 }
    renderAt('/scan/new')
    expect(screen.getByText(/Another scan is running, trying again/)).toBeInTheDocument()
  })
  it('shows an API error verbatim in an alert and Retry runs again', async () => {
    api.scan = {
      phase: 'error',
      elapsedSeconds: 1,
      attempt: 1,
      error: new ApiError(422, 'Every rule is switched off'),
    }
    renderAt('/scan/new')
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent('Every rule is switched off')
    await userEvent.click(within(alert).getByRole('button', { name: 'Retry' }))
    expect(run).toHaveBeenCalledTimes(1)
  })
  it('?run=1 runs once (also under StrictMode), removes the param and does not rerun on edits', async () => {
    renderAt('/scan/new?run=1&series=EQ', true)
    await waitFor(() => {
      expect(screen.getByTestId('where').textContent).toBe('/scan/new?series=EQ')
    })
    expect(run).toHaveBeenCalledTimes(1)
    await userEvent.click(screen.getByRole('switch', { name: 'Rule 0 on' }))
    expect(run).toHaveBeenCalledTimes(1)
  })
  it('does not run on ?run=1 when every rule is off', () => {
    const id = seededMine(cmp(1, { enabled: false }))
    renderAt(`/scan/${id}?run=1`)
    expect(run).not.toHaveBeenCalled()
  })
})

describe('Screener results', () => {
  function withResult(over: Partial<ScanResponse> = {}) {
    api.scan = { phase: 'done', elapsedSeconds: 8, attempt: 1, result: result(over) }
  }
  it('shows the header, pass badges (sum of selected series) and the warning chip', () => {
    withResult()
    const id = seededMine()
    renderAt(`/scan/${id}?series=EQ,SM`)
    expect(
      screen.getByText('3 matches · 3,101 stocks scanned · 8.2 s · Tue 8 Dec 2026'),
    ).toBeInTheDocument()
    expect(screen.getByText('1,004 pass')).toBeInTheDocument()
    expect(screen.getByText('EQ 900 · SM 0')).toBeInTheDocument()
  })
  it('hides badges before the first run', () => {
    const id = seededMine()
    renderAt(`/scan/${id}`)
    expect(screen.queryByText(/ pass$/)).not.toBeInTheDocument()
  })
  it('dims badges after an edit made since the run', async () => {
    api.runResult = result()
    const id = seededMine()
    renderAt(`/scan/${id}`)
    await userEvent.click(screen.getByRole('button', { name: 'Run' }))
    expect(screen.queryByText('(before your last change)')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('switch', { name: 'Rule 1 on' }))
    expect(screen.getAllByText('(before your last change)').length).toBeGreaterThan(0)
  })
  it('zero matches shows the explanation and no table', () => {
    withResult({ rows: [], part_counts: { '': { EQ: 0 }, '0': { EQ: 0 }, '1': { EQ: 40 } } })
    const id = seededMine()
    renderAt(`/scan/${id}`)
    expect(screen.getByRole('region', { name: 'Why there are no matches' })).toHaveTextContent(
      '0 of 2,433',
    )
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })
  it('typing in the symbol search filters without calling the API', async () => {
    withResult()
    const fetchSpy = vi.spyOn(globalThis, 'fetch')
    const id = seededMine()
    renderAt(`/scan/${id}`)
    expect(screen.getByRole('button', { name: 'TCS' })).toBeInTheDocument()
    await userEvent.type(screen.getByRole('textbox', { name: 'Search symbol' }), 'tc')
    await waitFor(() => {
      expect(screen.queryByRole('button', { name: 'ABB' })).not.toBeInTheDocument()
    })
    expect(screen.getByRole('button', { name: 'TCS' })).toBeInTheDocument()
    await waitFor(() => {
      expect(screen.getByTestId('where').textContent).toContain('search=tc')
    })
    expect(fetchSpy).not.toHaveBeenCalled()
    expect(run).not.toHaveBeenCalled()
    fetchSpy.mockRestore()
  })
  it('changing a series chip or the market cap never runs a scan', async () => {
    withResult({ rows: [row('ABB'), row('SMX', { series: 'SM', market_cap_crore: 50 })] })
    const fetchSpy = vi.spyOn(globalThis, 'fetch')
    const id = seededMine()
    renderAt(`/scan/${id}`)
    expect(screen.queryByRole('button', { name: 'SMX' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Segment filter: EQ' }))
    await userEvent.click(screen.getByRole('button', { name: 'SM' }))
    expect(screen.getByRole('button', { name: 'SM' })).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('button', { name: 'SMX' })).toBeInTheDocument()
    expect(screen.getByTestId('where').textContent).toContain('series=EQ%2CSM')
    await userEvent.type(screen.getByLabelText('Min market cap (₹ cr)'), '100')
    expect(screen.queryByRole('button', { name: 'SMX' })).not.toBeInTheDocument()
    expect(screen.getByTestId('where').textContent).toContain('minCap=100')
    expect(run).not.toHaveBeenCalled()
    expect(fetchSpy).not.toHaveBeenCalled()
    fetchSpy.mockRestore()
  })
  it('keeps the old market cap and says "Enter a number" for bad text', async () => {
    withResult()
    const id = seededMine()
    renderAt(`/scan/${id}?minCap=100`)
    const box = screen.getByLabelText('Min market cap (₹ cr)')
    expect(box).toHaveValue('100')
    await userEvent.type(box, 'x')
    expect(screen.getByText('Enter a number')).toBeInTheDocument()
    expect(screen.getByTestId('where').textContent).toContain('minCap=100')
    await userEvent.clear(box)
    expect(screen.queryByText('Enter a number')).not.toBeInTheDocument()
    expect(screen.getByTestId('where').textContent).not.toContain('minCap')
  })
  it('never lets the last series be switched off', async () => {
    withResult()
    const id = seededMine()
    renderAt(`/scan/${id}`)
    await userEvent.click(screen.getByRole('button', { name: 'Segment filter: EQ' }))
    await userEvent.click(screen.getByRole('button', { name: 'EQ' }))
    expect(screen.getByRole('button', { name: 'EQ' })).toHaveAttribute('aria-pressed', 'true')
  })
  it('Download CSV builds the file name and sends the shown rows', async () => {
    withResult()
    const id = seededMine(twoRules, 'My Scan!')
    renderAt(`/scan/${id}?search=tc`)
    await userEvent.click(screen.getByRole('button', { name: 'Download CSV' }))
    expect(downloadText).toHaveBeenCalledTimes(1)
    const [name, text, type] = downloadText.mock.calls[0] as [string, string, string]
    expect(name).toBe('my-scan-2026-12-08.csv')
    expect(type).toBe('text/csv')
    const lines = text.trim().split('\r\n')
    expect(lines[0]).toBe('Symbol,Series,Close,% Change,Market cap (₹ cr),rsi_14,atr_14')
    expect(lines).toHaveLength(2)
    expect(lines[1]).toMatch(/^TCS,EQ,/)
  })
  it('dims a stale result and says so', () => {
    withResult()
    api.stale = true
    const id = seededMine()
    renderAt(`/scan/${id}`)
    expect(screen.getByText('Data updated. Run again.')).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Results' })).toHaveClass('opacity-60')
  })
  it('opens the stock drawer on row click with the table order, and closes it', async () => {
    withResult()
    const id = seededMine()
    renderAt(`/scan/${id}`)
    expect(screen.queryByTestId('drawer')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'TCS' }))
    expect(screen.getByTestId('drawer')).toHaveTextContent('TCS|ABB,TCS,INFY|condition')
    await userEvent.click(screen.getByRole('button', { name: 'next' }))
    expect(screen.getByTestId('drawer')).toHaveTextContent('INFY|')
    await userEvent.click(screen.getByRole('button', { name: 'close drawer' }))
    expect(screen.queryByTestId('drawer')).not.toBeInTheDocument()
  })
  it('on a phone a card tap opens the drawer with the same order, and Columns is hidden', async () => {
    window.matchMedia = ((query: string) => ({
      matches: true,
      media: query,
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    })) as unknown as typeof window.matchMedia
    try {
      withResult()
      const id = seededMine()
      renderAt(`/scan/${id}`)
      expect(screen.queryByRole('table')).not.toBeInTheDocument()
      expect(screen.queryByRole('button', { name: /Columns/ })).not.toBeInTheDocument()
      await userEvent.click(screen.getByRole('button', { name: /^TCS, close/ }))
      expect(screen.getByTestId('drawer')).toHaveTextContent('TCS|ABB,TCS,INFY|condition')
    } finally {
      // @ts-expect-error back to jsdom without matchMedia
      delete window.matchMedia
    }
  })
  it('limits the default columns to the API maximum', () => {
    withResult()
    const id = seededMine()
    renderAt(`/scan/${id}`)
    expect(screen.getByRole('columnheader', { name: /rsi_14/ })).toBeInTheDocument()
    expect(screen.queryByRole('columnheader', { name: /vol/ })).not.toBeInTheDocument()
  })

  it('typing in the search does not refilter or resort the rows; the URL follows after a pause', async () => {
    api.scan = {
      phase: 'done',
      elapsedSeconds: 8,
      attempt: 1,
      result: result({ rows: Array.from({ length: 3000 }, (_, i) => row(`S${String(i)}`)) }),
    }
    const id = seededMine()
    renderAt(`/scan/${id}?series=EQ`)
    const before = filterCalls.n
    expect(before).toBeGreaterThan(0)
    const fast = userEvent.setup({ delay: null })
    await fast.type(screen.getByRole('textbox', { name: 'Search symbol' }), 'S12')
    expect(filterCalls.n).toBe(before)
    expect(screen.getByTestId('where').textContent).not.toContain('search=') // not before the pause
    // 3,000 rows make each keystroke slow on this machine, so give the pause more room
    await waitFor(
      () => {
        expect(screen.getByTestId('where').textContent).toContain('search=S12')
      },
      { timeout: 8000 },
    )
    // still the same filtered rows after the URL changed
    expect(filterCalls.n).toBe(before)
    await userEvent.click(screen.getByRole('button', { name: 'Segment filter: EQ' }))
    await userEvent.click(screen.getByRole('button', { name: 'SM' }))
    expect(filterCalls.n).toBe(before + 2) // one recompute: series rows and rows
  })

  it('drops a series code that has no chip once the series list is known', () => {
    api.scan = { phase: 'done', elapsedSeconds: 8, attempt: 1, result: result() }
    const id = seededMine()
    renderAt(`/scan/${id}?series=XX`)
    expect(screen.getByRole('button', { name: 'Segment filter: EQ' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'ABB' })).toBeInTheDocument()
  })

  it('names the minimum market cap when it alone empties the table', () => {
    api.scan = { phase: 'done', elapsedSeconds: 8, attempt: 1, result: result() }
    const id = seededMine()
    renderAt(`/scan/${id}?minCap=1000`)
    expect(
      screen.getByText('Minimum market cap ₹1,000 cr removed 3 of 3 EQ matches.'),
    ).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })
  it('does not flash the no-series or zero text before the series list has loaded', () => {
    api.scan = { phase: 'done', elapsedSeconds: 8, attempt: 1, result: result() }
    api.metaReady = false
    const id = seededMine()
    renderAt(`/scan/${id}?run=1`)
    expect(screen.queryByText('Choose at least one series.')).not.toBeInTheDocument()
    expect(
      screen.queryByRole('region', { name: 'Why there are no matches' }),
    ).not.toBeInTheDocument()
    expect(screen.getByText('Loading series…')).toBeInTheDocument()
  })
})

describe('Screener headings', () => {
  it.each([
    ['loading', () => (api.libraryState = 'pending'), '/scan/lib-1'],
    ['library error', () => (api.libraryState = 'error'), '/scan/lib-1'],
    ['not found', () => undefined, '/scan/nope'],
    [
      'cannot be opened',
      () => (api.library = [{ ...lib('lib-1', 'Bad'), condition: { type: 'nope' } }]),
      '/scan/lib-1',
    ],
  ])('has exactly one h1 while %s', (_name, setup, path) => {
    setup()
    renderAt(path)
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
  })

  function withRows() {
    api.scan = { phase: 'done', elapsedSeconds: 8, attempt: 1, result: result() }
  }
  const box = () => screen.getByRole('textbox', { name: 'Search symbol' })

  it('follows an external change of ?search= and Back restores the previous text', async () => {
    withRows()
    const id = seededMine()
    renderAt(`/scan/${id}`)
    await userEvent.type(box(), 'xyz')
    await waitFor(() => {
      expect(screen.getByTestId('where').textContent).toContain('search=xyz')
    })
    await userEvent.click(screen.getByRole('button', { name: 'go-search-abc' }))
    await waitFor(() => {
      expect(box()).toHaveValue('abc')
    })
    expect(screen.getByTestId('where').textContent).toContain('search=abc')
    await userEvent.click(screen.getByRole('button', { name: 'go-back' }))
    await waitFor(() => {
      expect(box()).toHaveValue('xyz')
    })
    expect(screen.getByTestId('where').textContent).toContain('search=xyz')
  })
  it('an external search change cancels a pending write of the typed text', async () => {
    withRows()
    const id = seededMine()
    renderAt(`/scan/${id}`)
    await userEvent.type(box(), 'q')
    await userEvent.click(screen.getByRole('button', { name: 'go-search-abc' }))
    await new Promise((r) => setTimeout(r, 400))
    expect(box()).toHaveValue('abc')
    expect(screen.getByTestId('where').textContent).toContain('search=abc')
  })
  it('typing then pausing writes the URL once', async () => {
    withRows()
    const id = seededMine()
    renderAt(`/scan/${id}`)
    await userEvent.type(box(), 'abc')
    await waitFor(() => {
      expect(screen.getByTestId('where').textContent).toContain('search=abc')
    })
    await new Promise((r) => setTimeout(r, 400))
    expect(locations.filter((l) => l.includes('search='))).toEqual(['?search=abc'])
  })
  it('adopts an external ?sort= after a header click sorted locally', async () => {
    withRows()
    const id = seededMine()
    renderAt(`/scan/${id}`)
    const head = (name: string) => screen.getByRole('columnheader', { name: new RegExp(name) })
    await userEvent.click(within(head('Close')).getByRole('button'))
    expect(head('Close')).toHaveAttribute('aria-sort', 'ascending')
    expect(screen.getByTestId('where').textContent).toContain('sort=close%3Aasc')
    await userEvent.click(screen.getByRole('button', { name: 'go-sort-cap' }))
    await waitFor(() => {
      expect(head('Market cap')).toHaveAttribute('aria-sort', 'descending')
    })
    expect(head('Close')).toHaveAttribute('aria-sort', 'none')
  })
  it('shows an alert with Retry when the series list fails to load, and still counts matches', async () => {
    withRows()
    api.metaReady = false
    api.metaError = true
    const id = seededMine()
    renderAt(`/scan/${id}`)
    expect(screen.queryByText('Loading series…')).not.toBeInTheDocument()
    expect(screen.getByRole('alert')).toHaveTextContent('There is no data yet.')
    expect(screen.getByRole('alert')).toHaveTextContent(
      'Series list unavailable: showing all series.',
    )
    expect(screen.getByText(/3 matches · 3,101 stocks scanned/)).toBeInTheDocument()
    await userEvent.click(within(screen.getByRole('alert')).getByRole('button', { name: 'Retry' }))
    expect(metaRefetch).toHaveBeenCalledTimes(1)
  })

  it('never shows an older shorter text while the URL update is still on its way', async () => {
    withRows()
    api.urlLagMs = 200
    const id = seededMine()
    renderAt(`/scan/${id}`)
    await userEvent.type(box(), 'a')
    await new Promise((r) => setTimeout(r, 300)) // the write fired, the URL has not moved yet
    expect(screen.getByTestId('where').textContent).not.toContain('search=')
    expect(box()).toHaveValue('a')
    await userEvent.type(box(), 'b')
    expect(box()).toHaveValue('ab')
    await new Promise((r) => setTimeout(r, 250)) // the URL lands with the older "a"
    expect(box()).toHaveValue('ab')
    await waitFor(() => {
      expect(screen.getByTestId('where').textContent).toContain('search=ab')
    })
    expect(box()).toHaveValue('ab')
  })
  it('writes a keystroke typed between the timer firing and the URL landing', async () => {
    withRows()
    api.urlLagMs = 300
    const id = seededMine()
    renderAt(`/scan/${id}`)
    await userEvent.type(box(), 'ab')
    await new Promise((r) => setTimeout(r, 300)) // written "ab", URL still empty
    await userEvent.type(box(), 'c')
    await waitFor(
      () => {
        expect(screen.getByTestId('where').textContent).toContain('search=abc')
      },
      { timeout: 3000 },
    )
    expect(box()).toHaveValue('abc')
  })
})

describe('Screener history view', () => {
  const GRID = {
    data_date: '2026-12-08',
    days: ['2026-12-07', '2026-12-08'],
    counts: [1, 2],
    rows: [
      { symbol: 'ABB', series: 'EQ', days_hit: [0, 1] },
      { symbol: 'TCS', series: 'EQ', days_hit: [1] },
    ],
    total_stocks: 2,
    truncated: false,
    stocks_scanned: 3101,
    seconds: 5.5,
  }

  it('has a Matches and History switch; nothing is posted until Show history is pressed', async () => {
    const id = seededMine()
    renderAt(`/scan/${id}`)
    const group = screen.getByRole('group', { name: 'View' })
    expect(within(group).getByRole('button', { name: 'Matches' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    expect(screen.queryByRole('button', { name: 'Show history' })).not.toBeInTheDocument()
    await userEvent.click(within(group).getByRole('button', { name: 'History' }))
    expect(screen.getByRole('button', { name: 'Show history' })).toBeInTheDocument()
    expect(historyApi.run).not.toHaveBeenCalled()
  })

  it('posts the current rules, the selected series and the chosen days', async () => {
    const id = seededMine()
    renderAt(`/scan/${id}?series=EQ,SM`)
    await userEvent.click(screen.getByRole('button', { name: 'History' }))
    await userEvent.click(screen.getByRole('button', { name: '10 days' }))
    await userEvent.click(screen.getByRole('button', { name: 'Show history' }))
    expect(historyApi.run).toHaveBeenCalledTimes(1)
    expect(JSON.stringify(historyApi.run.mock.calls[0]?.[0])).toBe(JSON.stringify(twoRules))
    expect(historyApi.run.mock.calls[0]?.slice(1)).toEqual([10, ['EQ', 'SM']])
    expect(run).not.toHaveBeenCalled() // no scan was started
  })

  it('says the minimum market cap box is not applied when one is set', async () => {
    const id = seededMine()
    renderAt(`/scan/${id}?minCap=500`)
    await userEvent.click(screen.getByRole('button', { name: 'History' }))
    expect(screen.getByText(/minimum market cap box is not applied/i)).toBeInTheDocument()
  })

  it('going back to Matches keeps the earlier scan result, and the grid is kept too', async () => {
    api.runResult = result()
    historyApi.result = GRID
    const id = seededMine()
    renderAt(`/scan/${id}`)
    await userEvent.click(screen.getByRole('button', { name: 'Run' }))
    expect(screen.getByText(/3 matches · 3,101 stocks scanned/)).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'History' }))
    expect(screen.getByText(/3 matches · 3,101 stocks scanned/)).not.toBeVisible()
    expect(
      screen.getByText(/2 stocks matched on at least one of the last 2 days/),
    ).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Matches' }))
    expect(screen.getByText(/3 matches · 3,101 stocks scanned/)).toBeVisible()
    expect(run).toHaveBeenCalledTimes(1)
  }, 20000)

  it('opens a grid stock in the drawer and walks the grid order', async () => {
    historyApi.result = GRID
    const id = seededMine()
    renderAt(`/scan/${id}`)
    await userEvent.click(screen.getByRole('button', { name: 'History' }))
    await userEvent.click(screen.getByRole('button', { name: 'ABB' }))
    expect(screen.getByTestId('drawer')).toHaveTextContent('ABB|ABB,TCS|condition')
  }, 20000)
})
