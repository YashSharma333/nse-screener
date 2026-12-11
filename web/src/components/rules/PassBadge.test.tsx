import { render, screen } from '@testing-library/react'
import { PassBadge } from './PassBadge'

describe('PassBadge', () => {
  it('shows nothing before the first run', () => {
    const { container } = render(<PassBadge counts={undefined} series={['EQ']} />)
    expect(container).toBeEmptyDOMElement()
  })
  it('sums the selected series with Indian grouping and ignores the others', () => {
    render(<PassBadge counts={{ EQ: 100000, SM: 2345, ST: 9 }} series={['EQ', 'SM']} />)
    expect(screen.getByText('1,02,345 pass')).toBeInTheDocument()
    expect(screen.queryByText(/·/)).not.toBeInTheDocument()
  })
  it('warns with every selected series count when one has 0 passing', () => {
    render(<PassBadge counts={{ SM: 2, ST: 0, EQ: 50 }} series={['SM', 'ST']} />)
    expect(screen.getByText('2 pass')).toBeInTheDocument()
    expect(screen.getByText('SM 2 · ST 0')).toBeInTheDocument()
  })
  it('treats a series missing from the counts as 0', () => {
    render(<PassBadge counts={{ EQ: 5 }} series={['EQ', 'SM']} />)
    expect(screen.getByText('EQ 5 · SM 0')).toBeInTheDocument()
  })
  it('is dimmed and says so in text when outdated', () => {
    render(<PassBadge counts={{ EQ: 5 }} series={['EQ']} outdated />)
    expect(screen.getByText('(before your last change)')).toBeInTheDocument()
    expect(screen.getByText('5 pass').parentElement).toHaveClass('opacity-50')
  })
})
