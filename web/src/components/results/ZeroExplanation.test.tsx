import { render, screen } from '@testing-library/react'
import { ZeroExplanation } from './ZeroExplanation'

describe('ZeroExplanation', () => {
  it('shows the headline as plain text in a labelled region', () => {
    const headline =
      'No SM stocks match. "<img src=x onerror=alert(1)>" is passed by 0 of 3 SM stocks.'
    const { container } = render(<ZeroExplanation explanation={{ headline, blockers: [] }} />)
    expect(screen.getByRole('region', { name: 'Why there are no matches' })).toHaveTextContent(
      headline,
    )
    expect(container.querySelector('img')).toBeNull()
  })

  it('lists the blockers', () => {
    render(
      <ZeroExplanation
        explanation={{
          headline: 'No SM stocks match.',
          blockers: [{ path: '0', text: 'close > 5', series: 'SM', passing: 2, scanned: 383 }],
        }}
      />,
    )
    expect(screen.getByText('close > 5: 2 of 383 SM stocks pass')).toBeInTheDocument()
  })
})
