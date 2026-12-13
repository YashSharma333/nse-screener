import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { vi } from 'vitest'
import { RuleRow } from './RuleRow'

describe('RuleRow', () => {
  it('has a named switch that reports changes', async () => {
    const onChange = vi.fn()
    render(
      <RuleRow
        switchName="Rule 1.0 on"
        text="close is above 1"
        checked
        effectivelyOn
        onCheckedChange={onChange}
      />,
    )
    const sw = screen.getByRole('switch', { name: 'Rule 1.0 on' })
    expect(sw).toHaveAttribute('aria-checked', 'true')
    await userEvent.click(sw)
    expect(onChange).toHaveBeenCalledWith(false)
    expect(screen.queryByText('(off)')).not.toBeInTheDocument()
  })
  it('off is dimmed, struck through and says (off)', () => {
    render(
      <RuleRow
        switchName="Rule 0 on"
        text="close is above 1"
        checked={false}
        effectivelyOn={false}
        onCheckedChange={vi.fn()}
      />,
    )
    expect(screen.getByText('close is above 1')).toHaveClass('line-through', 'opacity-60')
    expect(screen.getByText('(off)')).toBeInTheDocument()
    expect(screen.getByRole('switch', { name: 'Rule 0 on' })).toHaveAttribute(
      'aria-checked',
      'false',
    )
  })
})
