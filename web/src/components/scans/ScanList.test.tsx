import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, vi } from 'vitest'
import { __resetForTests } from '@/store/myScans'
import { NewScanButton } from './NewScanButton'
import { ScanList } from './ScanList'
import { libScan, renderAt } from './testUtils'

vi.mock('@/api/hooks', () => ({
  useCheckLines: () => ({ data: undefined, isError: true, isPending: false }),
}))

beforeEach(() => {
  localStorage.clear()
  __resetForTests()
})

describe('ScanList', () => {
  it('renders three library cards with badges', () => {
    renderAt(<ScanList scans={[libScan(1), libScan(2), libScan(3)]} dataDate={null} />)
    expect(screen.getAllByRole('article')).toHaveLength(3)
    expect(screen.getAllByText('Library')).toHaveLength(3)
  })
  it('search filters by rule text, case-insensitively and instantly', async () => {
    const scans = [
      libScan(1, { lines: [{ path: '', text: 'Volume is above 5', on: true }] }),
      libScan(2),
      libScan(3, { name: 'Other', description: 'x' }),
    ]
    renderAt(<ScanList scans={scans} dataDate={null} />)
    await userEvent.type(screen.getByRole('searchbox', { name: 'Search scans' }), 'volume')
    expect(screen.getAllByRole('article')).toHaveLength(1)
    expect(screen.getByRole('article', { name: 'Library scan 1' })).toBeInTheDocument()
  })
  it('search matches name and description', async () => {
    renderAt(<ScanList scans={[libScan(1), libScan(2)]} dataDate={null} />)
    await userEvent.type(screen.getByRole('searchbox'), 'DESCRIPTION 2')
    expect(screen.getAllByRole('article')).toHaveLength(1)
    await userEvent.clear(screen.getByRole('searchbox'))
    await userEvent.type(screen.getByRole('searchbox'), 'zzz')
    expect(screen.queryAllByRole('article')).toHaveLength(0)
    expect(screen.getByText(/No scans match/)).toBeInTheDocument()
  })
  it('shows 20 of 25 and Show more adds the rest', async () => {
    const scans = Array.from({ length: 25 }, (_, i) => libScan(i + 1))
    renderAt(<ScanList scans={scans} dataDate={null} />)
    expect(screen.getAllByRole('article')).toHaveLength(20)
    expect(screen.getByText('Showing 20 of 25')).toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Show more' }))
    expect(screen.getAllByRole('article')).toHaveLength(25)
    expect(screen.getByText('Showing 25 of 25')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Show more' })).toBeNull()
    expect(screen.getByText('Showing 25 of 25')).toHaveFocus()
  })
  it('every button has an accessible name', () => {
    renderAt(<ScanList scans={[libScan(1), libScan(2)]} dataDate={null} />)
    for (const b of screen.getAllByRole('button')) expect(b).toHaveAccessibleName()
  })
})

describe('NewScanButton', () => {
  it('links to /scan/new', async () => {
    renderAt(<NewScanButton />)
    await userEvent.click(screen.getByRole('link', { name: /new scan/i }))
    expect(screen.getByTestId('where')).toHaveTextContent('/scan/new')
  })
})
