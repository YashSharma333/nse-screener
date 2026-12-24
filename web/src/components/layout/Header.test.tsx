import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { beforeEach, vi } from 'vitest'
import { Header, type HeaderUser } from './Header'

const health = vi.hoisted(() => ({
  data: undefined as { ok: boolean; stale: boolean; data_date: string | null } | undefined,
  isError: false,
}))
vi.mock('@/api/hooks', () => ({
  useHealth: () => ({ data: health.data, isError: health.isError }),
  useAuthMe: () => ({ data: null, isPending: false, isError: false }),
}))

function Where() {
  const location = useLocation()
  return <p data-testid="where">{location.pathname}</p>
}

function renderHeader(path = '/', user?: HeaderUser | null) {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter initialEntries={[path]}>
        <Header user={user} />
        <Routes>
          <Route path="*" element={<Where />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  )
}

beforeEach(() => {
  health.isError = false
  localStorage.clear()
  document.documentElement.classList.remove('dark')
})

describe('Header data badge', () => {
  it('shows the data date and fresh state', () => {
    health.data = { ok: true, stale: false, data_date: '2026-12-08' }
    renderHeader()
    expect(screen.getByText(/Data as of Tue 8 Dec 2026/)).toBeInTheDocument()
    expect(screen.getByText(/fresh/)).toBeInTheDocument()
  })
  it('turns amber and says stale when data is old', () => {
    health.data = { ok: true, stale: true, data_date: '2026-12-08' }
    renderHeader()
    expect(screen.getByTestId('data-badge')).toHaveClass('text-amber-700')
    expect(screen.getByText(/stale/)).toBeInTheDocument()
  })
  it('says the status is unavailable, in amber, when the health call fails', () => {
    health.data = undefined
    health.isError = true
    renderHeader()
    expect(screen.getByText('Data status unavailable')).toBeInTheDocument()
    expect(screen.getByTestId('data-badge')).toHaveClass('text-amber-700')
    expect(screen.queryByText(/Checking data/)).toBeNull()
  })
  it('turns red when there is no data yet', () => {
    health.data = { ok: false, stale: false, data_date: null }
    renderHeader()
    expect(screen.getByText('No data yet')).toBeInTheDocument()
    expect(screen.getByTestId('data-badge')).toHaveClass('text-red-700')
  })
})

describe('theme switch', () => {
  it('cycles light, dark, system and sets the dark class', async () => {
    health.data = { ok: true, stale: false, data_date: '2026-12-08' }
    const user = userEvent.setup()
    renderHeader()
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

describe('top navigation', () => {
  it('renders sticky top nav with logo link, desktop links and active states', () => {
    health.data = { ok: true, stale: false, data_date: '2026-12-08' }
    renderHeader('/backtests/abcdef123456')
    expect(screen.getByRole('link', { name: 'NSE Screener' })).toHaveAttribute('href', '/')
    expect(screen.getByRole('navigation', { name: 'Main' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Scans' })).toHaveAttribute('href', '/scan/new')
    expect(screen.getByRole('link', { name: 'Dashboard' })).toHaveAttribute('href', '/dashboard')
    expect(screen.getByRole('link', { name: 'Backtester' })).toHaveAttribute(
      'aria-current',
      'page',
    )
    expect(screen.getByRole('link', { name: 'About' })).toHaveAttribute('href', '/about')
  })

  it('opens Screener dropdown and triggers Import JSON dialog', async () => {
    health.data = { ok: true, stale: false, data_date: '2026-12-08' }
    const user = userEvent.setup()
    renderHeader()
    await user.click(screen.getByRole('button', { name: 'Screener' }))
    expect(screen.getByRole('menuitem', { name: 'New Scan' })).toHaveAttribute('href', '/scan/new')
    expect(screen.getByRole('menuitem', { name: 'Starter Scans' })).toHaveAttribute(
      'href',
      '/dashboard',
    )
    await user.click(screen.getByRole('menuitem', { name: 'Import JSON' }))
    expect(screen.getByRole('dialog', { name: 'Import JSON' })).toBeInTheDocument()
  })

  it('jumps to a stock chart from the Charts dropdown', async () => {
    health.data = { ok: true, stale: false, data_date: '2026-12-08' }
    const user = userEvent.setup()
    renderHeader()
    await user.click(screen.getByRole('button', { name: 'Charts' }))
    const input = screen.getByRole('combobox', { name: 'Stock symbol' })
    await user.type(input, 'infy')
    await user.click(screen.getByRole('button', { name: 'Go' }))
    expect(screen.getByTestId('where')).toHaveTextContent('/stock/INFY')
  })

  it('opens Sign in dialog with email/password tabs and Google link when logged out', async () => {
    health.data = { ok: true, stale: false, data_date: '2026-12-08' }
    const user = userEvent.setup()
    renderHeader()
    await user.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(screen.getByRole('dialog', { name: 'Sign in' })).toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'Sign in' })).toHaveAttribute('aria-selected', 'true')
    expect(screen.getByRole('tab', { name: 'Create account' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Continue with Google' })).toHaveAttribute(
      'href',
      '/api/auth/google?next=%2Fdashboard',
    )
    await user.click(screen.getByRole('tab', { name: 'Create account' }))
    expect(screen.getByRole('dialog', { name: 'Create account' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(screen.queryByRole('dialog', { name: 'Create account' })).not.toBeInTheDocument()
  })

  it('shows Admin link only for owner accounts', () => {
    health.data = { ok: true, stale: false, data_date: '2026-12-08' }
    const { unmount } = renderHeader('/', { name: 'Asha Rao', email: 'asha@example.com', role: 'user' })
    expect(screen.queryByRole('link', { name: 'Admin' })).not.toBeInTheDocument()
    unmount()
    renderHeader('/', { name: 'Owner', email: 'owner@example.com', role: 'owner' })
    expect(screen.getByRole('link', { name: 'Admin' })).toHaveAttribute('href', '/admin')
  })

  it('renders user menu trigger when signed in', async () => {
    health.data = { ok: true, stale: false, data_date: '2026-12-08' }
    const user = userEvent.setup()
    renderHeader('/', { name: 'Asha Rao', email: 'asha@example.com' })
    await user.click(screen.getByRole('button', { name: 'Account menu for Asha Rao' }))
    expect(screen.getByText('asha@example.com')).toBeInTheDocument()
  })

  it('opens mobile navigation sheet', async () => {
    health.data = { ok: true, stale: false, data_date: '2026-12-08' }
    const user = userEvent.setup()
    renderHeader()
    await user.click(screen.getByRole('button', { name: 'Open menu' }))
    expect(screen.getByRole('navigation', { name: 'Mobile navigation' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'About' })).toBeInTheDocument()
  })
})
