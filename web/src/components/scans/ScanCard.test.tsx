import { act, renderHook, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, vi } from 'vitest'
import { __resetForTests, useMyScans } from '@/store/myScans'
import { cmp, sampleTree } from '@/model/fixtures'
import { ScanCard } from './ScanCard'
import { libScan, renderAt } from './testUtils'

interface CheckState {
  data: unknown
  isError: boolean
  isPending: boolean
}
const check = vi.hoisted((): { value: CheckState; calls: boolean[] } => ({
  value: { data: undefined, isError: false, isPending: true },
  calls: [],
}))
vi.mock('@/api/hooks', () => ({
  useCheckLines: (condition: unknown) => {
    check.calls.push(condition !== undefined)
    return check.value
  },
}))
const push = vi.fn()
vi.mock('@/hooks/useMessages', () => ({ useMessages: () => ({ push }) }))

beforeEach(() => {
  localStorage.clear()
  __resetForTests()
  push.mockClear()
  check.calls = []
  check.value = { data: undefined, isError: false, isPending: true }
})

describe('library card', () => {
  it('shows only the number when the data date is unknown', () => {
    renderAt(<ScanCard scan={libScan(1, { lastCount: 42 })} dataDate={null} />)
    expect(screen.getByText('42')).toBeInTheDocument()
    expect(screen.queryByText(/on —/)).toBeNull()
  })
  it('gives each Show rules button its own name', () => {
    renderAt(<ScanCard scan={libScan(1)} dataDate={null} />)
    expect(screen.getByRole('button', { name: 'Show rules for Library scan 1' })).toHaveAttribute(
      'aria-expanded',
      'false',
    )
  })
  it('shows badge, name, description and "not run yet"', () => {
    renderAt(<ScanCard scan={libScan(1)} dataDate="2026-12-08" />)
    const card = screen.getByRole('article', { name: 'Library scan 1' })
    expect(within(card).getByText('Library')).toBeInTheDocument()
    expect(within(card).getByText('Description 1')).toBeInTheDocument()
    expect(within(card).getByText('not run yet')).toBeInTheDocument()
  })
  it('shows "42 on 8 Dec"', () => {
    renderAt(<ScanCard scan={libScan(1, { lastCount: 42 })} dataDate="2026-12-08" />)
    expect(screen.getByText('42 on 8 Dec')).toBeInTheDocument()
  })
  it('counts switched-off rules from the tree, an off group switching off its children', () => {
    const grp = (children: unknown[], extra: object = {}) =>
      ({ type: 'group', mode: 'all', children, ...extra }) as never
    const { unmount } = renderAt(
      <ScanCard
        scan={libScan(1, { condition: grp([cmp(1), cmp(2, { enabled: false })]) })}
        dataDate={null}
      />,
    )
    expect(screen.getByText('1 rule off')).toBeInTheDocument()
    unmount()
    renderAt(
      <ScanCard
        scan={libScan(1, { condition: grp([cmp(1), grp([cmp(2), cmp(3)], { enabled: false })]) })}
        dataDate={null}
      />,
    )
    expect(screen.getByText('3 rules off')).toBeInTheDocument()
  })
  it('shows the same count on a library card and on its copy', () => {
    const condition = {
      type: 'group',
      mode: 'all',
      children: [cmp(1), { type: 'group', mode: 'any', enabled: false, children: [cmp(2)] }],
    } as never
    const { unmount } = renderAt(<ScanCard scan={libScan(1, { condition })} dataDate={null} />)
    const lib = screen.getByText(/rules? off/).textContent
    unmount()
    renderAt(
      <ScanCard
        scan={{ kind: 'mine', id: 'my-1', name: 'c', description: '', condition }}
        dataDate={null}
      />,
    )
    expect(screen.getByText(/rules? off/).textContent).toBe(lib)
  })
  it('has Run, Copy and Download JSON but no Edit or Delete', () => {
    renderAt(<ScanCard scan={libScan(1)} dataDate={null} />)
    expect(screen.getByRole('button', { name: /^Run/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /^Copy/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: /^Download JSON/ })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /^Edit/ })).toBeNull()
    expect(screen.queryByRole('button', { name: /^Delete/ })).toBeNull()
  })
  it('Run opens the scan with ?run=1', async () => {
    renderAt(<ScanCard scan={libScan(1)} dataDate={null} />)
    await userEvent.click(screen.getByRole('button', { name: /^Run/ }))
    expect(screen.getByTestId('where')).toHaveTextContent('/scan/lib-1?run=1')
  })
  it('Copy creates a My scan and opens it', async () => {
    let seen: ReturnType<typeof useMyScans>['scans'] = []
    function Probe() {
      seen = useMyScans().scans
      return null
    }
    renderAt(
      <>
        <Probe />
        <ScanCard scan={libScan(1)} dataDate={null} />
      </>,
    )
    await userEvent.click(screen.getByRole('button', { name: /^Copy/ }))
    expect(seen).toHaveLength(1)
    expect(seen[0]?.name).toBe('Copy of Library scan 1')
    expect(seen[0]?.copiedFrom).toBe('lib-1')
    expect(screen.getByTestId('where').textContent).toMatch(/^\/scan\/my-/)
  })
  it('expands to show its rules', async () => {
    renderAt(<ScanCard scan={libScan(1)} dataDate={null} />)
    expect(screen.queryByText('close is above 1')).toBeNull()
    await userEvent.click(screen.getByRole('button', { name: /show rules/i }))
    expect(screen.getByText('close is above 1')).toBeInTheDocument()
  })
  it('downloads a strategy-shaped file named from the scan', async () => {
    const create = vi.fn(() => 'blob:x')
    Object.assign(URL, { createObjectURL: create, revokeObjectURL: vi.fn() })
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
    renderAt(<ScanCard scan={libScan(1, { name: 'RSI Momentum Trail' })} dataDate={null} />)
    await userEvent.click(screen.getByRole('button', { name: /^Download JSON/ }))
    expect(click).toHaveBeenCalled()
    const blob = (create.mock.calls[0] as unknown as [Blob])[0]
    expect(JSON.parse(await blob.text())).toMatchObject({
      name: 'RSI Momentum Trail',
      entry: { condition: cmp(1) },
    })
    click.mockRestore()
  })
})

describe('My card', () => {
  const mineScan = {
    kind: 'mine' as const,
    id: 'my-1',
    name: 'Mine one',
    description: 'my desc',
    condition: sampleTree(),
  }
  it('shows Mine badge, not run yet and the off count from the tree', () => {
    renderAt(<ScanCard scan={mineScan} dataDate={null} />)
    expect(screen.getByText('Mine')).toBeInTheDocument()
    expect(screen.getByText('not run yet')).toBeInTheDocument()
    expect(screen.getByText('1 rule off')).toBeInTheDocument()
    for (const n of ['Run', 'Edit', 'Copy', 'Delete', 'Download JSON']) {
      expect(screen.getByRole('button', { name: new RegExp(`^${n}`) })).toBeInTheDocument()
    }
  })
  it('fetches the rules only when expanded and shows them', async () => {
    check.value = {
      data: { ok: true, errors: [], lines: [{ path: '', text: 'rule text here', on: true }] },
      isError: false,
      isPending: false,
    }
    renderAt(<ScanCard scan={mineScan} dataDate={null} />)
    expect(check.calls).toHaveLength(0)
    await userEvent.click(screen.getByRole('button', { name: /show rules/i }))
    expect(check.calls).toHaveLength(1)
    expect(screen.getByText('rule text here')).toBeInTheDocument()
  })
  it('says the rules could not be read when the check fails or is not ok', async () => {
    check.value = { data: undefined, isError: true, isPending: false }
    renderAt(<ScanCard scan={mineScan} dataDate={null} />)
    await userEvent.click(screen.getByRole('button', { name: /show rules/i }))
    expect(screen.getByText('Could not read the rules just now.')).toBeInTheDocument()
  })
  it('shows the first check error when the answer is not ok', async () => {
    check.value = {
      data: { ok: false, errors: [{ path: '0', message: 'Unknown field "foo"' }], lines: [] },
      isError: false,
      isPending: false,
    }
    renderAt(<ScanCard scan={mineScan} dataDate={null} />)
    await userEvent.click(screen.getByRole('button', { name: /show rules/i }))
    expect(screen.getByText('Unknown field "foo"')).toBeInTheDocument()
    expect(screen.queryByText('Could not read the rules just now.')).toBeNull()
  })
  it('Edit opens the scan without ?run', async () => {
    renderAt(<ScanCard scan={mineScan} dataDate={null} />)
    await userEvent.click(screen.getByRole('button', { name: /^Edit/ }))
    expect(screen.getByTestId('where')).toHaveTextContent(/^\/scan\/my-1$/)
  })
})

describe('My card delete and copy', () => {
  let id = ''
  beforeEach(() => {
    const store = renderHook(() => useMyScans())
    act(() => {
      id = store.result.current.add('Mine one', 'my desc', cmp(5)).id
    })
    store.unmount()
  })
  function Harness() {
    return (
      <>
        <Count />
        <ScanCard
          scan={{ kind: 'mine', id, name: 'Mine one', description: 'my desc', condition: cmp(5) }}
          dataDate={null}
        />
      </>
    )
  }
  function Count() {
    return <p data-testid="count">{useMyScans().scans.length}</p>
  }
  it('Delete asks first and removes only after Confirm', async () => {
    renderAt(<Harness />)
    await userEvent.click(screen.getByRole('button', { name: /^Delete/ }))
    const dialog = screen.getByRole('dialog')
    await userEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }))
    expect(screen.getByTestId('count')).toHaveTextContent('1')
    await userEvent.click(screen.getByRole('button', { name: /^Delete/ }))
    await userEvent.click(
      within(screen.getByRole('dialog')).getByRole('button', { name: 'Confirm' }),
    )
    expect(screen.getByTestId('count')).toHaveTextContent('0')
  })
  it('Copy duplicates and opens the copy', async () => {
    renderAt(<Harness />)
    await userEvent.click(screen.getByRole('button', { name: /^Copy/ }))
    expect(screen.getByTestId('where').textContent).toMatch(/^\/scan\/my-/)
  })
  it('Copy of an unknown id shows an error and stays', async () => {
    renderAt(
      <ScanCard
        scan={{ kind: 'mine', id: 'my-gone', name: 'x', description: '', condition: cmp(1) }}
        dataDate={null}
      />,
    )
    await userEvent.click(screen.getByRole('button', { name: /^Copy/ }))
    expect(push).toHaveBeenCalledWith('error', expect.any(String))
    expect(screen.queryByTestId('where')).toBeNull()
  })
})
