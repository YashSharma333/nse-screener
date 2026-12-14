import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { NumberEditor, parseNumber } from './NumberEditor'

function setup(props: Partial<React.ComponentProps<typeof NumberEditor>> = {}) {
  const onApply = vi.fn()
  render(<NumberEditor value={50} label="Length of SMA" onApply={onApply} {...props} />)
  return { onApply, user: userEvent.setup() }
}

describe('parseNumber', () => {
  it('accepts integers and decimals, nothing else', () => {
    expect(parseNumber('100')).toBe(100)
    expect(parseNumber(' -2.5 ')).toBe(-2.5)
    expect(parseNumber('.5')).toBe(0.5)
    expect(parseNumber('5.')).toBe(5)
    expect(parseNumber('\n 7\t')).toBe(7)
    for (const bad of ['', 'abc', '1e5', '1,5', '1.2.3', 'Infinity'])
      expect(parseNumber(bad)).toBeNull()
  })
})

describe('NumberEditor', () => {
  it('applies a typed number on Enter', async () => {
    const { onApply, user } = setup()
    await user.click(screen.getByRole('button', { name: /Length of SMA: 50/ }))
    const input = screen.getByRole('textbox', { name: 'Length of SMA' })
    await user.clear(input)
    await user.type(input, '100{Enter}')
    expect(onApply).toHaveBeenCalledWith(100)
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
  })
  it('accepts decimals', async () => {
    const { onApply, user } = setup({ value: 2 })
    await user.click(screen.getByRole('button', { name: /Edit/ }))
    const input = screen.getByRole('textbox')
    await user.clear(input)
    await user.type(input, '2.5{Enter}')
    expect(onApply).toHaveBeenCalledWith(2.5)
  })
  it('shows "Enter a number" for bad input and keeps the old value', async () => {
    const { onApply, user } = setup()
    await user.click(screen.getByRole('button', { name: /Edit/ }))
    const input = screen.getByRole('textbox')
    await user.clear(input)
    await user.type(input, 'abc{Enter}')
    expect(screen.getByRole('alert')).toHaveTextContent('Enter a number')
    expect(onApply).not.toHaveBeenCalled()
    expect(input).toHaveAttribute('aria-invalid', 'true')
  })
  it('Escape cancels without applying', async () => {
    const { onApply, user } = setup()
    await user.click(screen.getByRole('button', { name: /Edit/ }))
    await user.type(screen.getByRole('textbox'), '9')
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
    expect(onApply).not.toHaveBeenCalled()
  })
  it('asks for a whole number when integer is set', async () => {
    const { onApply, user } = setup({ integer: true, min: 1 })
    await user.click(screen.getByRole('button', { name: /Edit/ }))
    const input = screen.getByRole('textbox')
    await user.clear(input)
    await user.type(input, '2.5{Enter}')
    expect(screen.getByRole('alert')).toHaveTextContent('Enter a whole number')
    await user.clear(input)
    await user.type(input, '0{Enter}')
    expect(screen.getByRole('alert')).toHaveTextContent('Enter 1 or more')
    expect(onApply).not.toHaveBeenCalled()
  })
  it('returns focus to the word when Escape closes the editor', async () => {
    const { user } = setup()
    const trigger = screen.getByRole('button', { name: /Edit/ })
    await user.click(trigger)
    await user.keyboard('{Escape}')
    expect(trigger).toHaveFocus()
  })
  it('applies "5." and text with spaces around it', async () => {
    const { onApply, user } = setup()
    await user.click(screen.getByRole('button', { name: /Edit/ }))
    const input = screen.getByRole('textbox')
    await user.clear(input)
    await user.type(input, ' 5. {Enter}')
    expect(onApply).toHaveBeenCalledWith(5)
  })
})
