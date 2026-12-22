import { screen } from '@testing-library/react'
import { renderAt } from '@/components/scans/testUtils'
import About from './About'

describe('About', () => {
  it('renders coverage, corporate-action adjustments, survivorship disclosure and links', () => {
    renderAt(<About />)
    expect(screen.getByRole('heading', { level: 1, name: 'About NSE Screener' })).toBeInTheDocument()
    expect(screen.getByText('NSE EOD Data Coverage')).toBeInTheDocument()
    expect(screen.getByText('Corporate-Action Adjustment Accuracy')).toBeInTheDocument()
    expect(screen.getByText(/Survivorship-Bias/i)).toBeInTheDocument()
    expect(screen.getByText(/survivorship_biased/)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Open Screener' })).toHaveAttribute('href', '/scan/new')
    expect(screen.getByRole('link', { name: 'View Dashboard' })).toHaveAttribute(
      'href',
      '/dashboard',
    )
  })
})
