import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { RuleLine } from './RuleLine'
import { sampleCatalog } from '@/model/samples/catalog'
import type { CompareNode } from '@/model/tree'

const catalog = sampleCatalog()
const emaSma: CompareNode = {
  type: 'compare',
  op: '>',
  left: { type: 'indicator', name: 'ema', params: { length: 20 } },
  right: { type: 'indicator', name: 'sma', params: { length: 50 } },
}

function setup(node: CompareNode = emaSma) {
  const onChange = vi.fn()
  render(<RuleLine catalog={catalog} path="1.0" node={node} onChange={onChange} />)
  return { onChange, user: userEvent.setup() }
}

describe('RuleLine', () => {
  it('edits a number inside an indicator', async () => {
    const { onChange, user } = setup()
    await user.click(screen.getByRole('button', { name: /Right SMA length: 50/ }))
    const input = screen.getByRole('textbox')
    await user.clear(input)
    await user.type(input, '100{Enter}')
    expect(onChange).toHaveBeenCalledWith('1.0', {
      ...emaSma,
      right: { type: 'indicator', name: 'sma', params: { length: 100 } },
    })
  })
  it('does not call onChange for text that is not a number', async () => {
    const { onChange, user } = setup()
    await user.click(screen.getByRole('button', { name: /Right SMA length: 50/ }))
    const input = screen.getByRole('textbox')
    await user.clear(input)
    await user.type(input, 'abc{Enter}')
    expect(screen.getByRole('alert')).toHaveTextContent('Enter a number')
    expect(onChange).not.toHaveBeenCalled()
  })
  it('lists the catalog operators with plain names and applies "Crossed above"', async () => {
    const { onChange, user } = setup()
    await user.click(screen.getByRole('button', { name: 'Operator: Greater than' }))
    const items = screen.getAllByRole('menuitemradio').map((i) => i.textContent)
    expect(items).toHaveLength(catalog.compare_ops.length)
    await user.click(screen.getByRole('menuitemradio', { name: 'Crossed above' }))
    expect(onChange).toHaveBeenCalledWith('1.0', { ...emaSma, op: catalog.compare_ops[6] })
  })
  it('switches a price operand to the first catalog index and back', async () => {
    const node: CompareNode = {
      type: 'compare',
      op: '>',
      left: { type: 'field', name: 'close', days_ago: 1 },
      right: { type: 'number', value: 10 },
    }
    const { onChange, user } = setup(node)
    await user.click(screen.getByRole('button', { name: 'Left: switch to an index value' }))
    expect(onChange).toHaveBeenCalledWith('1.0', {
      ...node,
      left: { type: 'index', index: 'NIFTY 500', name: 'close', days_ago: 1 },
    })
  })
  it('switches an index operand back to a price', async () => {
    const node: CompareNode = {
      type: 'compare',
      op: '>',
      left: { type: 'index', index: 'NIFTY 500', name: 'close' },
      right: { type: 'number', value: 10 },
    }
    const { onChange, user } = setup(node)
    await user.click(screen.getByRole('button', { name: 'Left: switch to a stock price' }))
    expect(onChange).toHaveBeenCalledWith('1.0', {
      ...node,
      left: { type: 'field', name: 'close' },
    })
  })
  it('changes a field and days ago', async () => {
    const node: CompareNode = {
      type: 'compare',
      op: '>',
      left: { type: 'field', name: 'close' },
      right: { type: 'number', value: 10 },
    }
    const { onChange, user } = setup(node)
    await user.click(screen.getByRole('button', { name: 'Left field: Close' }))
    await user.click(screen.getByRole('menuitemradio', { name: 'Volume' }))
    expect(onChange).toHaveBeenLastCalledWith('1.0', {
      ...node,
      left: { type: 'field', name: 'volume' },
    })
    await user.click(screen.getByRole('button', { name: /Left days ago: today/ }))
    await user.clear(screen.getByRole('textbox'))
    await user.type(screen.getByRole('textbox'), '3{Enter}')
    expect(onChange).toHaveBeenLastCalledWith('1.0', {
      ...node,
      left: { type: 'field', name: 'close', days_ago: 3 },
    })
  })
  it('offers a choice menu for output parameters', async () => {
    const macd: CompareNode = {
      type: 'compare',
      op: '>',
      left: {
        type: 'indicator',
        name: 'macd',
        params: { fast: 12, slow: 26, signal: 9, output: 'line' },
      },
      right: { type: 'number', value: 0 },
    }
    const { onChange, user } = setup(macd)
    await user.click(screen.getByRole('button', { name: 'Left MACD output: Line' }))
    await user.click(screen.getByRole('menuitemradio', { name: 'Histogram' }))
    const changed = onChange.mock.calls[0]?.[1] as CompareNode
    expect(changed.left).toMatchObject({ params: { output: 'histogram' } })
  })
  it('every word is a named button reachable by Tab', async () => {
    const { user } = setup()
    const group = screen.getByRole('group')
    const buttons = within(group).getAllByRole('button')
    expect(buttons.length).toBeGreaterThanOrEqual(7)
    for (const b of buttons) {
      expect(b).toHaveAccessibleName()
      expect(b).not.toHaveAttribute('tabindex', '-1')
    }
    await user.tab()
    expect(buttons[0]).toHaveFocus()
    await user.tab()
    expect(buttons[1]).toHaveFocus()
  })
})
