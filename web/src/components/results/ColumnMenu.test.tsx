import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ColumnMenu } from './ColumnMenu'

const all = ['rsi_14', 'sma_50', 'volume']

async function open() {
  await userEvent.click(screen.getByRole('button', { name: 'Columns' }))
}

describe('ColumnMenu', () => {
  it('lists a checkbox per column, checked for the selected ones', async () => {
    render(<ColumnMenu all={all} selected={['sma_50']} onChange={vi.fn()} />)
    await open()
    expect(screen.getAllByRole('checkbox')).toHaveLength(3)
    expect(screen.getByRole('checkbox', { name: 'sma_50' })).toBeChecked()
    expect(screen.getByRole('checkbox', { name: 'rsi_14' })).not.toBeChecked()
  })

  it('reports the new selection, keeping the order of all', async () => {
    const onChange = vi.fn()
    render(<ColumnMenu all={all} selected={['volume']} onChange={onChange} />)
    await open()
    await userEvent.click(screen.getByRole('checkbox', { name: 'rsi_14' }))
    expect(onChange).toHaveBeenCalledWith(['rsi_14', 'volume'])
    await userEvent.click(screen.getByRole('checkbox', { name: 'volume' }))
    expect(onChange).toHaveBeenLastCalledWith([])
  })

  it('disables the unchecked boxes at the maximum and explains why', async () => {
    render(<ColumnMenu all={all} selected={['rsi_14', 'sma_50']} max={2} onChange={vi.fn()} />)
    await open()
    expect(screen.getByRole('checkbox', { name: 'volume' })).toBeDisabled()
    expect(screen.getByRole('checkbox', { name: 'rsi_14' })).toBeEnabled()
    expect(screen.getByText('At most 2 columns can be shown.')).toBeInTheDocument()
  })
})
