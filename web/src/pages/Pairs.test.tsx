import { render, screen } from '@testing-library/react'
import { MemoryRouter } from 'react-router-dom'
import Pairs from './Pairs'

describe('Pairs', () => {
  it('renders heading, scan inputs, and Scan Pairs button', () => {
    render(
      <MemoryRouter>
        <Pairs />
      </MemoryRouter>,
    )
    expect(screen.getByRole('heading', { level: 1, name: 'Pair Trading' })).toBeInTheDocument()
    expect(screen.getByLabelText('Lookback days')).toBeInTheDocument()
    expect(screen.getByLabelText('Min |Z-Score|')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Scan Pairs' })).toBeInTheDocument()
  })
})
