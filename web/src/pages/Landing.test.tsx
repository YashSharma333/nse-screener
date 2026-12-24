import { screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { vi } from 'vitest'
import { renderAt } from '@/components/scans/testUtils'
import Landing from './Landing'

vi.mock('@/api/hooks', () => ({
  useAuthMe: () => ({ data: null, isPending: false, isError: false }),
}))

describe('Landing', () => {
  it('shows hero, starter scans, features, disclaimer footer and links', () => {
    renderAt(<Landing />)
    expect(
      screen.getByRole('heading', { level: 1, name: 'Build, verify, and backtest NSE stock scans' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Launch Screener' })).toHaveAttribute(
      'href',
      '/scan/new',
    )
    expect(screen.getByRole('link', { name: 'Browse Scans' })).toHaveAttribute('href', '/dashboard')
    expect(screen.getByRole('link', { name: /Golden Cross/i })).toHaveAttribute(
      'href',
      '/scan/golden_cross',
    )
    expect(screen.getByRole('link', { name: /RSI Oversold Bounce/i })).toHaveAttribute(
      'href',
      '/scan/rsi_oversold_bounce',
    )
    expect(screen.getByRole('heading', { level: 3, name: 'Golden Cross' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 3, name: 'Condition Builder' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 3, name: 'Adjusted Charts' })).toBeInTheDocument()
    expect(
      screen.getByRole('heading', { level: 3, name: 'History Grid' }),
    ).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 3, name: 'Backtester' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Backtester' })).toHaveAttribute('href', '/backtests')
    expect(screen.getByRole('link', { name: /Data & methodology/i })).toHaveAttribute(
      'href',
      '/about',
    )
  })

  it('validates and jumps to a stock chart', async () => {
    const user = userEvent.setup()
    renderAt(<Landing />)
    const input = screen.getByRole('combobox', { name: 'Stock symbol' })
    await user.type(input, 'bad symbol!')
    await user.click(screen.getByRole('button', { name: 'Open chart' }))
    expect(screen.getByRole('alert')).toHaveTextContent(/valid NSE symbol/i)

    await user.clear(input)
    await user.type(input, 'tcs')
    await user.click(screen.getByRole('button', { name: 'Open chart' }))
    expect(screen.getByTestId('where')).toHaveTextContent('/stock/TCS')
  })

  it('opens the Sign in dialog from hero CTA', async () => {
    const user = userEvent.setup()
    renderAt(<Landing />)
    await user.click(screen.getByRole('button', { name: 'Sign in with Google' }))
    expect(screen.getByRole('dialog', { name: 'Sign in' })).toBeInTheDocument()
  })
})
