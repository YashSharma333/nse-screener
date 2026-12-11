import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { vi } from 'vitest'
import { UniverseFilters, type UniverseFiltersProps } from './UniverseFilters'

function setup(over: Partial<UniverseFiltersProps> = {}) {
  const props: UniverseFiltersProps = {
    chips: [
      { series: 'EQ', matches: 42, scanned: 2433 },
      { series: 'SM', matches: 0, scanned: 383 },
    ],
    selected: ['EQ'],
    onToggleSeries: vi.fn(),
    minCapText: '',
    onMinCapChange: vi.fn(),
    ...over,
  }
  render(<UniverseFilters {...props} />)
  return props
}

describe('UniverseFilters', () => {
  it('shows matches / scanned with Indian grouping and aria-pressed', () => {
    setup({ chips: [{ series: 'EQ', matches: 42, scanned: 250000 }, { series: 'SM' }] })
    expect(screen.getByRole('button', { name: 'EQ 42 / 2,50,000' })).toHaveAttribute(
      'aria-pressed',
      'true',
    )
    expect(screen.getByRole('button', { name: 'SM' })).toHaveAttribute('aria-pressed', 'false')
  })
  it('toggles a chip', async () => {
    const props = setup()
    await userEvent.click(screen.getByRole('button', { name: 'SM 0 / 383' }))
    expect(props.onToggleSeries).toHaveBeenCalledWith('SM')
  })
  it('reports typed market cap text and shows an error', async () => {
    const props = setup({ minCapError: 'Enter a number' })
    await userEvent.type(screen.getByLabelText('Min market cap (₹ cr)'), '5')
    expect(props.onMinCapChange).toHaveBeenCalledWith('5')
    expect(screen.getByText('Enter a number')).toBeInTheDocument()
    expect(screen.getByLabelText('Min market cap (₹ cr)')).toHaveAttribute('aria-invalid', 'true')
  })
})
