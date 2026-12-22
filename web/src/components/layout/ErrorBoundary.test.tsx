import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { Link, MemoryRouter } from 'react-router-dom'
import { vi } from 'vitest'
import App from '@/App'

vi.mock('@/api/hooks', () => ({
  useHealth: () => ({ data: { ok: true, stale: false, data_date: '2026-12-08' } }),
  useAuthMe: () => ({ data: null, isPending: false, isError: false }),
}))
vi.mock('@/routes', async () => {
  const { useLocation } = await import('react-router-dom')
  return {
    AppRoutes: () => {
      const { pathname } = useLocation()
      if (pathname === '/boom') throw new Error('kaboom')
      return (
        <p>
          fine page <a href="/boom">x</a>
        </p>
      )
    },
  }
})

afterEach(() => {
  vi.restoreAllMocks()
})

describe('ErrorBoundary in App', () => {
  it('shows a plain message, keeps the header and resets on navigation', async () => {
    const spy = vi.spyOn(console, 'error').mockImplementation(() => undefined)
    function Nav() {
      return <Link to="/ok">go ok</Link>
    }
    render(
      <QueryClientProvider client={new QueryClient()}>
        <MemoryRouter initialEntries={['/boom']}>
          <App />
          <Nav />
        </MemoryRouter>
      </QueryClientProvider>,
    )
    expect(screen.getByText('Something went wrong on this page.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Reload' })).toBeInTheDocument()
    expect(screen.getByRole('banner')).toBeInTheDocument()
    expect(screen.getByRole('navigation', { name: 'Main' })).toBeInTheDocument()
    expect(spy).toHaveBeenCalled()
    await userEvent.click(screen.getByRole('link', { name: 'go ok' }))
    expect(screen.getByText(/fine page/)).toBeInTheDocument()
    expect(screen.queryByText('Something went wrong on this page.')).toBeNull()
  })
})
