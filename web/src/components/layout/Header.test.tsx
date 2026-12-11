import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, vi } from 'vitest'
import { Header } from './Header'

const health = vi.hoisted(() => ({
  data: undefined as { ok: boolean; stale: boolean; data_date: string | null } | undefined,
  isError: false,
}))
vi.mock('@/api/hooks', () => ({
  useHealth: () => ({ data: health.data, isError: health.isError }),
}))

beforeEach(() => {
  health.isError = false
  localStorage.clear()
  document.documentElement.classList.remove('dark')
})

describe('Header data badge', () => {
  it('shows the data date and fresh state', () => {
    health.data = { ok: true, stale: false, data_date: '2026-12-08' }
    render(<Header />)
    expect(screen.getByText(/Data as of Tue 8 Dec 2026/)).toBeInTheDocument()
    expect(screen.getByText(/fresh/)).toBeInTheDocument()
  })
  it('turns amber and says stale when data is old', () => {
    health.data = { ok: true, stale: true, data_date: '2026-12-08' }
    render(<Header />)
    expect(screen.getByTestId('data-badge')).toHaveClass('text-amber-700')
    expect(screen.getByText(/stale/)).toBeInTheDocument()
  })
  it('says the status is unavailable, in amber, when the health call fails', () => {
    health.data = undefined
    health.isError = true
    render(<Header />)
    expect(screen.getByText('Data status unavailable')).toBeInTheDocument()
    expect(screen.getByTestId('data-badge')).toHaveClass('text-amber-700')
    expect(screen.queryByText(/Checking data/)).toBeNull()
  })
  it('turns red when there is no data yet', () => {
    health.data = { ok: false, stale: false, data_date: null }
    render(<Header />)
    expect(screen.getByText('No data yet')).toBeInTheDocument()
    expect(screen.getByTestId('data-badge')).toHaveClass('text-red-700')
  })
})

describe('theme switch', () => {
  it('cycles light, dark, system and sets the dark class', async () => {
    health.data = { ok: true, stale: false, data_date: '2026-12-08' }
    const user = userEvent.setup()
    render(<Header />)
    const btn = screen.getByRole('button', { name: /theme/i })
    expect(btn).toHaveAccessibleName(/system/i)
    await user.click(btn) // system -> light
    expect(localStorage.getItem('nse.theme')).toBe('light')
    expect(document.documentElement).not.toHaveClass('dark')
    await user.click(btn) // light -> dark
    expect(localStorage.getItem('nse.theme')).toBe('dark')
    expect(document.documentElement).toHaveClass('dark')
    await user.click(btn) // dark -> system
    expect(localStorage.getItem('nse.theme')).toBe('system')
  })
})
