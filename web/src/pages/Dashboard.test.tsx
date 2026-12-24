import { act, renderHook, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, vi } from 'vitest'
import { ApiError } from '@/api/errors'
import { renderAt } from '@/components/scans/testUtils'
import { cmp } from '@/model/fixtures'
import { __resetForTests, useMyScans } from '@/store/myScans'
import Dashboard from './Dashboard'

interface ScansState {
  data: unknown
  isPending: boolean
  isError: boolean
  error: unknown
  refetch: () => void
}
const api = vi.hoisted((): { scans: ScansState } => ({
  scans: {
    data: undefined,
    isPending: false,
    isError: false,
    error: null,
    refetch: () => undefined,
  },
}))
vi.mock('@/api/hooks', () => ({
  useAuthMe: () => ({ data: null, isPending: false, isError: false }),
  useScans: () => api.scans,
  useMyScans: () => ({
    data: undefined,
    isPending: false,
    isError: false,
    error: null,
    refetch: vi.fn(),
  }),
  useHealth: () => ({ data: { ok: true, stale: false, data_date: '2026-12-08' } }),
  useCheckLines: () => ({ data: undefined, isError: true, isPending: false }),
}))
vi.mock('@/hooks/useMessages', () => ({ useMessages: () => ({ push: vi.fn() }) }))

const condition = {
  type: 'compare',
  op: '>',
  left: { type: 'field', name: 'close' },
  right: { type: 'number', value: 1 },
}
function saved(i: number, extra: object = {}) {
  return {
    id: `lib-${String(i)}`,
    name: `Library ${String(i)}`,
    description: `desc ${String(i)}`,
    condition,
    last_count: null,
    lines: [{ path: '', text: `rule ${String(i)}`, on: true }],
    ...extra,
  }
}
function ok(data: unknown[]) {
  api.scans = { data, isPending: false, isError: false, error: null, refetch: vi.fn() }
}

beforeEach(() => {
  localStorage.clear()
  __resetForTests()
  ok([])
})

describe('Dashboard', () => {
  it('has one h1 and a New scan link', () => {
    ok([saved(1)])
    renderAt(<Dashboard />)
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
    expect(screen.getByRole('link', { name: /new scan/i })).toHaveAttribute('href', '/scan/new')
  })
  it('shows "42 on 8 Dec" using the health data date', () => {
    ok([saved(1, { last_count: 42 }), saved(2)])
    renderAt(<Dashboard />)
    expect(screen.getByText('42 on 8 Dec')).toBeInTheDocument()
    expect(screen.getByText('not run yet')).toBeInTheDocument()
  })
  it('lists library cards first, then My scans newest first', () => {
    const { result } = renderHook(() => useMyScans())
    act(() => {
      result.current.add('Older mine', '', cmp(1))
    })
    act(() => {
      const s = result.current.add('Newer mine', '', cmp(2))
      result.current.update(s.id, { description: 'bump' })
    })
    ok([saved(1)])
    renderAt(<Dashboard />)
    const names = screen
      .getAllByRole('article')
      .map((a) => within(a).getByRole('heading').textContent)
    expect(names).toEqual(['Library 1', 'Newer mine', 'Older mine'])
  })
  it('shows skeletons while loading', () => {
    api.scans = { ...api.scans, data: undefined, isPending: true }
    renderAt(<Dashboard />)
    expect(screen.getByLabelText('Loading scans')).toHaveAttribute('aria-busy', 'true')
  })
  it('shows the error detail and Retry refetches', async () => {
    const refetch = vi.fn()
    api.scans = {
      data: undefined,
      isPending: false,
      isError: true,
      error: new ApiError(0, 'Cannot reach the server.'),
      refetch,
    }
    renderAt(<Dashboard />)
    expect(screen.getByText('Cannot reach the server.')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(refetch).toHaveBeenCalled()
  })
  it('says there are no scans yet', () => {
    renderAt(<Dashboard />)
    expect(
      screen.getByText('No scans yet. Start with + New scan or import a JSON file.'),
    ).toBeInTheDocument()
  })
  it('invalid import shows the message and leaves the list unchanged', async () => {
    ok([saved(1)])
    renderAt(<Dashboard />)
    await userEvent.click(screen.getByRole('button', { name: 'Import JSON' }))
    const dialog = screen.getByRole('dialog')
    await userEvent.click(within(dialog).getByLabelText(/paste/i))
    await userEvent.paste('{nope')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Import' }))
    expect(within(dialog).getByRole('alert')).toHaveTextContent('not valid JSON')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(screen.getAllByRole('article')).toHaveLength(1)
  })
  it('a good import adds a Mine card', async () => {
    ok([])
    renderAt(<Dashboard />)
    await userEvent.click(screen.getByRole('button', { name: 'Import JSON' }))
    const dialog = screen.getByRole('dialog')
    await userEvent.click(within(dialog).getByLabelText(/paste/i))
    await userEvent.paste(JSON.stringify({ name: 'Brought in', entry: { condition } }))
    await userEvent.click(within(dialog).getByRole('button', { name: 'Import' }))
    expect(screen.getByRole('article', { name: 'Brought in' })).toBeInTheDocument()
  })
  it('Download all is disabled with no My scans and saves a backup otherwise', async () => {
    ok([saved(1)])
    const { unmount } = renderAt(<Dashboard />)
    expect(screen.getByRole('button', { name: 'Download all (backup)' })).toBeDisabled()
    unmount()
    const { result } = renderHook(() => useMyScans())
    act(() => {
      result.current.add('Mine', '', cmp(1))
    })
    const create = vi.fn(() => 'blob:x')
    Object.assign(URL, { createObjectURL: create, revokeObjectURL: vi.fn() })
    const names: string[] = []
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      names.push(this.download)
    })
    renderAt(<Dashboard />)
    await userEvent.click(screen.getByRole('button', { name: 'Download all (backup)' }))
    expect(names).toEqual(['nse-my-scans-backup.json'])
    click.mockRestore()
    vi.restoreAllMocks()
  })
  it('shows the store problem as a status notice', () => {
    localStorage.setItem('nse.myScans.v1', '{broken')
    __resetForTests()
    ok([saved(1)])
    renderAt(<Dashboard />)
    expect(screen.getByRole('status')).toHaveTextContent(/could not be read/)
  })
  it('every button has an accessible name', () => {
    ok([saved(1), saved(2)])
    renderAt(<Dashboard />)
    for (const b of screen.getAllByRole('button')) expect(b).toHaveAccessibleName()
  })
  it('says how many library scans could not be shown', () => {
    ok([saved(1), saved(2, { condition: { type: 'bogus' } })])
    renderAt(<Dashboard />)
    expect(screen.getAllByRole('article')).toHaveLength(1)
    expect(screen.getByText('1 library scan could not be shown.')).toBeInTheDocument()
  })
  it('does not claim there are no scans when all library scans were skipped', () => {
    ok([saved(1, { condition: 5 }), saved(2, { condition: null })])
    renderAt(<Dashboard />)
    expect(screen.getByText('2 library scans could not be shown.')).toBeInTheDocument()
    expect(screen.queryByText(/No scans yet/)).toBeNull()
  })
  it('moves focus to the search box after a confirmed delete', async () => {
    const { result } = renderHook(() => useMyScans())
    act(() => {
      result.current.add('Doomed', '', cmp(1))
    })
    ok([saved(1)])
    renderAt(<Dashboard />)
    await userEvent.click(screen.getByRole('button', { name: 'Delete Doomed' }))
    await userEvent.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Confirm' }),
    )
    expect(screen.queryByRole('article', { name: 'Doomed' })).toBeNull()
    await waitFor(() => {
      expect(screen.getByRole('searchbox', { name: 'Search scans' })).toHaveFocus()
    })
  })
})
