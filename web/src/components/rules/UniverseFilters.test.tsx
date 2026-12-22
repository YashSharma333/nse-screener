import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { vi } from 'vitest'
import { UniverseFilters, type UniverseFiltersProps } from './UniverseFilters'

function setup(over: Partial<UniverseFiltersProps> = {}) {
  const props: UniverseFiltersProps = {
    minCapText: '',
    onMinCapChange: vi.fn(),
    ...over,
  }
  render(<UniverseFilters {...props} />)
  return props
}

describe('UniverseFilters', () => {
  it('no longer renders the series pill bar (moved to root group header)', () => {
    setup()
    expect(screen.queryByRole('group', { name: 'Series' })).not.toBeInTheDocument()
  })
  it('reports typed market cap text and shows an error', async () => {
    const props = setup({ minCapError: 'Enter a number' })
    await userEvent.type(screen.getByLabelText('Min market cap (₹ cr)'), '5')
    expect(props.onMinCapChange).toHaveBeenCalledWith('5')
    expect(screen.getByText('Enter a number')).toBeInTheDocument()
    expect(screen.getByLabelText('Min market cap (₹ cr)')).toHaveAttribute('aria-invalid', 'true')
  })
})
