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
    await user.click(screen.getByRole('button', { name: /Left days ago: Daily/ }))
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
  describe('day first, indicators like calls', () => {
    const text = () => screen.getByRole('group').textContent
    const num = { type: 'number', value: 1 } as const
    it('writes Daily before a price field', () => {
      setup({ type: 'compare', op: '>', left: { type: 'field', name: 'close' }, right: num })
      expect(text()).toMatch(/^Daily Close/)
    })
    it('writes an indicator as Daily SMA(Close, 200)', () => {
      setup({
        type: 'compare',
        op: '>',
        left: { type: 'indicator', name: 'sma', params: { length: 200 } },
        right: num,
      })
      expect(text()).toMatch(/^Daily SMA\(Close, 200\)/)
    })
    it('writes an index operand as Daily <index> <field>', () => {
      setup({
        type: 'compare',
        op: '>',
        left: { type: 'index', index: 'NIFTY 50', name: 'close' },
        right: num,
      })
      expect(text()).toMatch(/^Daily NIFTY 50 Close/)
    })
    it('shows an indicator with no source and no parameters as just its name', () => {
      const bare = sampleCatalog()
      bare.indicators = [{ name: 'obv', summary: '', outputs: [], parameters: [] }]
      render(
        <RuleLine
          catalog={bare}
          path="1"
          node={{ type: 'compare', op: '>', left: { type: 'indicator', name: 'obv' }, right: num }}
          onChange={vi.fn()}
        />,
      )
      expect(screen.getByRole('group').textContent).toMatch(/^Daily OBV(?!\()/)
    })
    it('shows "10 day ago" after setting 10 and Daily again after 0, without a days_ago key', async () => {
      const node: CompareNode = {
        type: 'compare',
        op: '>',
        left: { type: 'field', name: 'close' },
        right: num,
      }
      const onChange = vi.fn()
      const user = userEvent.setup()
      const { rerender } = render(
        <RuleLine catalog={catalog} path="1" node={node} onChange={onChange} />,
      )
      await user.click(screen.getByRole('button', { name: /Left days ago/ }))
      await user.clear(screen.getByRole('textbox'))
      await user.type(screen.getByRole('textbox'), '10{Enter}')
      const set = onChange.mock.lastCall?.[1] as CompareNode
      rerender(<RuleLine catalog={catalog} path="1" node={set} onChange={onChange} />)
      expect(text()).toMatch(/^10 day ago Close/)
      await user.click(screen.getByRole('button', { name: /Left days ago: 10 day ago/ }))
      await user.clear(screen.getByRole('textbox'))
      await user.type(screen.getByRole('textbox'), '0{Enter}')
      const back = onChange.mock.lastCall?.[1] as CompareNode
      expect('days_ago' in back.left).toBe(false)
      rerender(<RuleLine catalog={catalog} path="1" node={back} onChange={onChange} />)
      expect(text()).toMatch(/^Daily Close/)
    })
    it('keeps an odd read-only value visible inside the brackets', () => {
      setup({
        type: 'compare',
        op: '>',
        left: { type: 'indicator', name: 'sma', params: { length: null } } as never,
        right: num,
      })
      expect(text()).toMatch(/SMA\(.*length: not set.*\)/)
    })
    it('writes a source and several params with a choice as MACD(Close, 12, 26, 9, Line)', () => {
      setup({
        type: 'compare',
        op: '>',
        left: {
          type: 'indicator',
          name: 'macd',
          params: { fast: 12, slow: 26, signal: 9, output: 'line' },
        },
        right: num,
      })
      expect(text()).toMatch(/^Daily MACD\(Close, 12, 26, 9, Line\)/)
    })
    it('keeps the call in one nowrap group, with the day word outside it', () => {
      // jsdom cannot measure layout, so this only pins the classes
      setup()
      const [call] = screen.getAllByTestId('indicator-call')
      expect(call).toHaveClass('flex-nowrap', 'whitespace-nowrap')
      expect(call?.textContent).toBe('EMA(Close, 20)')
    })
    it('keeps the old accessible names', () => {
      setup({
        type: 'compare',
        op: '>',
        left: { type: 'indicator', name: 'sma', params: { length: 200 } },
        right: { type: 'field', name: 'close' },
      })
      for (const name of [
        /^Left days ago/,
        'Left indicator: SMA',
        /^Left SMA source/,
        /^Left SMA length/,
        /^Right days ago/,
        'Right field: Close',
      ]) {
        expect(screen.getByRole('button', { name })).toBeInTheDocument()
      }
    })
  })
})
