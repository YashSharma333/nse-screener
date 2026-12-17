import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import { Sidebar } from './Sidebar'

describe('Sidebar', () => {
  it('is the main navigation and marks the active link', () => {
    render(
      <MemoryRouter initialEntries={['/watchlist']}>
        <Sidebar />
      </MemoryRouter>,
    )
    expect(screen.getByRole('navigation', { name: 'Main' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Watchlist' })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('link', { name: 'Scans' })).not.toHaveAttribute('aria-current')
  })
  it('is a bottom bar on narrow screens and a side column from md up', () => {
    render(
      <MemoryRouter>
        <Sidebar />
      </MemoryRouter>,
    )
    const nav = screen.getByRole('navigation', { name: 'Main' })
    expect(nav).toHaveClass('fixed', 'bottom-0', 'md:static')
  })
  it.each(['/', '/scan/x', '/scan/new'])('marks Scans active on %s', (path) => {
    render(
      <MemoryRouter initialEntries={[path]}>
        <Sidebar />
      </MemoryRouter>,
    )
    expect(screen.getByRole('link', { name: 'Scans' })).toHaveAttribute('aria-current', 'page')
    expect(screen.getByRole('link', { name: 'Watchlist' })).not.toHaveAttribute('aria-current')
  })
  it('has a Backtests link, active on its page and on a run', () => {
    for (const path of ['/backtests', '/backtests/abcdef123456']) {
      const { unmount } = render(
        <MemoryRouter initialEntries={[path]}>
          <Sidebar />
        </MemoryRouter>,
      )
      expect(screen.getByRole('link', { name: 'Backtests' })).toHaveAttribute('href', '/backtests')
      expect(screen.getByRole('link', { name: 'Backtests' })).toHaveAttribute(
        'aria-current',
        'page',
      )
      expect(screen.getByRole('link', { name: 'Scans' })).not.toHaveAttribute('aria-current')
      unmount()
    }
  })
})
