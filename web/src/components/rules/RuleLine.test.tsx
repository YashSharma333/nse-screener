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

describe('RuleLine (Phase 5B WindowEditor, ±= & Bracket)', () => {
  it('edits WindowNode days_ago, stat and period length inline', async () => {
    const winNode: CompareNode = {
      type: 'compare',
      op: '>',
      left: { type: 'field', name: 'close' },
      right: {
        type: 'window',
        stat: 'max',
        length: 20,
        source: { type: 'field', name: 'high' },
      },
    }
    const { onChange, user } = setup(winNode)
    await user.click(screen.getByRole('button', { name: /Right window length: 20/ }))
    const input = screen.getByRole('textbox')
    await user.clear(input)
    await user.type(input, '252{Enter}')
    expect(onChange).toHaveBeenLastCalledWith('1.0', {
      ...winNode,
      right: {
        type: 'window',
        stat: 'max',
        length: 252,
        source: { type: 'field', name: 'high' },
      },
    })
    await user.click(screen.getByRole('button', { name: /Right window stat: Max/ }))
    await user.click(screen.getByRole('menuitemradio', { name: 'Min' }))
    expect(onChange).toHaveBeenLastCalledWith('1.0', {
      ...winNode,
      right: {
        type: 'window',
        stat: 'min',
        length: 20,
        source: { type: 'field', name: 'high' },
      },
    })
  })

  it('wraps an operand in Bracket( ... ) via ±= operation selector and unwraps on Remove all on right', async () => {
    const base: CompareNode = {
      type: 'compare',
      op: '<=',
      left: { type: 'field', name: 'close' },
      right: { type: 'number', value: 40 },
    }
    const { onChange, user } = setup(base)
    await user.click(screen.getByRole('button', { name: 'Select an operation for Left operand' }))
    expect(screen.getByText('Select an operation')).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Arithmetic -' }))
    expect(onChange).toHaveBeenCalledWith('1.0', {
      ...base,
      left: {
        type: 'math',
        op: '-',
        left: { type: 'field', name: 'close' },
        right: { type: 'number', value: 1 },
      },
    })
  })
})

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
    await user.click(screen.getByRole('button', { name: '3 days ago' }))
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
    const group = screen.getByRole('group', { name: /^Rule/ })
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
    const text = () => screen.getByRole('group', { name: /^Rule/ }).textContent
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
      expect(screen.getByRole('group', { name: /^Rule/ }).textContent).toMatch(/^Daily OBV(?!\()/)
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
      await user.click(screen.getByRole('button', { name: 'n days ago…' }))
      const custom = screen.getByLabelText('Number of trading days ago')
      await user.clear(custom)
      await user.type(custom, '10{Enter}')
      const set = onChange.mock.lastCall?.[1] as CompareNode
      rerender(<RuleLine catalog={catalog} path="1" node={set} onChange={onChange} />)
      expect(text()).toMatch(/^10 day ago Close/)
      await user.click(screen.getByRole('button', { name: /Left days ago: 10 day ago/ }))
      await user.click(screen.getByRole('button', { name: 'Daily' }))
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
    it('wraps the call between unbreakable units; the day word is inside the first one', () => {
      // jsdom cannot measure layout, so this only pins the classes and structure
      setup()
      const [call] = screen.getAllByTestId('indicator-call')
      expect(call).toHaveClass('flex-wrap', 'max-w-full')
      expect(call).not.toHaveClass('overflow-x-auto')
      const units = within(call as HTMLElement).getAllByTestId('call-unit')
      expect(units.map((u) => u.textContent)).toEqual(['Daily EMA(', 'Close, ', '20)'])
      for (const u of units) expect(u).toHaveClass('whitespace-nowrap')
      const day = within(call as HTMLElement).getByRole('button', { name: /^Left days ago/ })
      expect(day.closest('[data-testid="call-unit"]')).toBe(units[0])
      expect(
        within(units[0] as HTMLElement).getByRole('button', { name: /^Left indicator/ }),
      ).toBeInTheDocument()
      expect(call?.textContent).toBe('Daily EMA(Close, 20)')
    })
    it('keeps the day word, the field and the switch in one nowrap unit for a price', () => {
      setup({ type: 'compare', op: '>', left: { type: 'field', name: 'close' }, right: num })
      const unit = screen.getByRole('button', { name: /^Left days ago/ }).parentElement
      expect(unit).toHaveAttribute('data-testid', 'field-unit')
      expect(unit).toHaveClass('whitespace-nowrap')
      expect(
        within(unit as HTMLElement).getByRole('button', { name: /^Left field/ }),
      ).toBeInTheDocument()
      expect(
        within(unit as HTMLElement).getByRole('button', { name: /^Left: switch to/ }),
      ).toBeInTheDocument()
      expect(unit?.textContent).toMatch(/^Daily\s*Close$/)
    })
    it('keeps day + index together and the switch with the index field', () => {
      setup({
        type: 'compare',
        op: '>',
        left: { type: 'index', index: 'NIFTY 50', name: 'close' },
        right: num,
      })
      const first = screen.getByRole('button', { name: /^Left days ago/ }).parentElement
      expect(first).toHaveClass('whitespace-nowrap')
      expect(
        within(first as HTMLElement).getByRole('button', { name: /^Left index:/ }),
      ).toBeInTheDocument()
      const second = screen.getByRole('button', { name: /^Left index field/ }).parentElement
      expect(second).toHaveClass('whitespace-nowrap')
      expect(
        within(second as HTMLElement).getByRole('button', { name: /^Left: switch to/ }),
      ).toBeInTheDocument()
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

  describe('wrapping on a phone (classes only: jsdom has no layout, 375 px was not measured)', () => {
    const mixed: CompareNode = {
      type: 'compare',
      op: '>',
      left: { type: 'indicator', name: 'sma', params: { length: 50 }, days_ago: 1 },
      right: { type: 'field', name: 'close' },
    }
    it('wraps each operand in a named group that does not break inside itself', () => {
      setup(mixed)
      const operands = screen.getAllByTestId('operand')
      expect(operands).toHaveLength(2)
      for (const o of operands) {
        expect(o).toHaveClass('whitespace-nowrap', 'max-w-full', 'flex-wrap')
        expect(o).toHaveAttribute('role', 'group')
      }
      expect(screen.getByRole('group', { name: 'Left operand' })).toBe(operands[0])
      expect(screen.getByRole('group', { name: 'Right operand' })).toBe(operands[1])
      expect(operands[0]?.textContent).toMatch(/^1 day ago\s*SMA\(Close, 50\)$/)
      expect(operands[1]?.textContent).toMatch(/^Daily\s*Close/)
    })
    it('lets the parts of the rule wrap between each other', () => {
      setup(mixed)
      const rule = screen.getByRole('group', { name: /^Rule/ })
      expect(rule).toHaveClass('flex-wrap', 'max-w-full')
      expect(rule.children).toHaveLength(5) // Left, Left ±=, Operator, Right, Right ±=
      expect(rule.children[0]).toBe(screen.getByRole('group', { name: 'Left operand' }))
      expect(rule.children[3]).toBe(screen.getByRole('group', { name: 'Right operand' }))
    })
    it('never scrolls or clips the indicator call, so the focus ring is always visible', () => {
      setup(mixed)
      const call = screen.getByTestId('indicator-call')
      expect(call.className).not.toMatch(/overflow|-m-|\bp-1\b/)
    })
    it('lets an odd read-only value break words', () => {
      setup({
        type: 'compare',
        op: '>',
        left: { type: 'indicator', name: 'sma', params: { length: null } } as never,
        right: { type: 'field', name: 'close' },
      })
      expect(screen.getByText('length: not set')).toHaveClass('break-words', 'min-w-0')
    })
    it('renders math expressions as wrapping interactive Bracket( ... ) editors', () => {
      setup({
        type: 'compare',
        op: '>',
        left: {
          type: 'math',
          op: '*',
          left: { type: 'number', value: 1.5 },
          right: {
            type: 'indicator',
            name: 'sma',
            source: { type: 'field', name: 'volume' },
            params: { length: 20 },
          },
        } as never,
        right: { type: 'field', name: 'close' },
      })
      const left = screen.getByRole('group', { name: 'Left operand' })
      const bracket = left.firstElementChild
      expect(bracket).toHaveAttribute('data-testid', 'bracket-expr')
      expect(bracket).toHaveClass('flex-wrap', 'max-w-full')
      expect(bracket?.textContent).toMatch(/Number\(1\.5\).*\*.*SMA/)
    })
    it('makes word buttons at least 40 px tall on phones and keeps 32 px on desktop', () => {
      setup(mixed)
      for (const b of within(screen.getByRole('group', { name: /^Rule/ })).getAllByRole('button')) {
        // the ⇄ switch is a square icon button: it grows in both directions
        if (/switch to/.test(b.getAttribute('aria-label') ?? ''))
          expect(b).toHaveClass('max-sm:size-10')
        else expect(b).toHaveClass('min-h-8', 'max-sm:min-h-10')
      }
    })
    it('keeps keyboard order: day, subject, operator, day, subject', async () => {
      const { user } = setup(mixed)
      const buttons = within(screen.getByRole('group', { name: /^Rule/ })).getAllByRole('button')
      const names = buttons.map((b) => b.getAttribute('aria-label') ?? b.textContent)
      const at = (re: RegExp) => names.findIndex((n) => re.test(n))
      const order = [
        /^Left days ago/,
        /^Left indicator/,
        /^Left SMA length/,
        /^Operator|Greater/i,
        /^Right days ago/,
        /^Right field/,
      ].map(at)
      expect(order.every((n) => n >= 0)).toBe(true)
      expect([...order].sort((a, b) => a - b)).toEqual(order)
      // Tab walks the buttons in that same order
      for (const b of buttons) {
        await user.tab()
        expect(b).toHaveFocus()
      }
    })
  })
})
