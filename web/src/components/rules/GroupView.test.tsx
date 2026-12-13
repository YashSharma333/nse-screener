import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { vi } from 'vitest'
import { GroupView, type GroupViewProps } from './GroupView'
import { cmp, sampleTree } from '@/model/fixtures'
import type { GroupNode } from '@/model/tree'

beforeAll(() => {
  // Radix Select needs these in jsdom
  Element.prototype.hasPointerCapture = () => false
  Element.prototype.setPointerCapture = () => undefined
  Element.prototype.releasePointerCapture = () => undefined
  Element.prototype.scrollIntoView = () => undefined
})

function setup(over: Partial<GroupViewProps> = {}) {
  const onChange = vi.fn()
  const props: GroupViewProps = {
    tree: sampleTree(),
    onChange,
    lines: new Map([
      ['0', 'close is above 1'],
      ['1.1', 'close is above 3'],
    ]),
    partCounts: undefined,
    selectedSeries: ['EQ'],
    outdated: false,
    ...over,
  }
  render(<GroupView {...props} />)
  return { onChange }
}

describe('GroupView', () => {
  it('shows rule text, a fallback "Rule <path>" and numbered groups', () => {
    setup()
    expect(screen.getByText('close is above 1')).toBeInTheDocument()
    expect(screen.getByText('Rule 1.0')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Group 1' })).toBeInTheDocument()
    expect(screen.getByRole('switch', { name: 'Group 1 on' })).toBeInTheDocument()
    // the root group has no switch
    expect(screen.queryByRole('switch', { name: /All rules on/ })).not.toBeInTheDocument()
  })
  it('switching a rule off calls onChange with enabled:false on exactly that path', async () => {
    const { onChange } = setup()
    await userEvent.click(screen.getByRole('switch', { name: 'Rule 1.1 on' }))
    const next = onChange.mock.calls[0]?.[0] as GroupNode
    const inner = next.children[1] as GroupNode
    expect(inner.children[1]).toHaveProperty('enabled', false)
    expect(next.children[0]).not.toHaveProperty('enabled')
    expect(inner.children[0]).toHaveProperty('enabled', false)
  })
  it('switching an off rule on removes the key', async () => {
    const { onChange } = setup()
    const sw = screen.getByRole('switch', { name: 'Rule 1.0 on' })
    expect(sw).toHaveAttribute('aria-checked', 'false')
    await userEvent.click(sw)
    const next = onChange.mock.calls[0]?.[0] as GroupNode
    expect((next.children[1] as GroupNode).children[0]).not.toHaveProperty('enabled')
  })
  it('marks off rules with text and dims descendants of an off group', () => {
    const tree = sampleTree()
    ;(tree.children[1] as GroupNode).enabled = false
    setup({ tree })
    expect(screen.getAllByText('(off)').length).toBe(3) // the group and both its rules
    expect(screen.getByRole('switch', { name: 'Rule 1.1 on' })).toHaveAttribute(
      'aria-checked',
      'true',
    )
  })
  it('uses a label as the group title', () => {
    const tree: GroupNode = {
      type: 'group',
      mode: 'all',
      children: [{ type: 'group', mode: 'any', label: 'Trend', children: [cmp(1)] }],
    }
    setup({ tree })
    expect(screen.getByRole('heading', { name: 'Trend' })).toBeInTheDocument()
    expect(screen.getByRole('switch', { name: 'Trend on' })).toBeInTheDocument()
  })
  it('numbers nested groups Group 1.1', () => {
    const tree: GroupNode = {
      type: 'group',
      mode: 'all',
      children: [
        {
          type: 'group',
          mode: 'any',
          children: [{ type: 'group', mode: 'all', children: [cmp(1)] }],
        },
      ],
    }
    setup({ tree })
    expect(screen.getByRole('heading', { name: 'Group 1.1' })).toBeInTheDocument()
  })
  it('shows a root compare as a single rule', () => {
    setup({ tree: cmp(5), lines: new Map([['', 'close is above 5']]) })
    expect(screen.getByText('close is above 5')).toBeInTheDocument()
    expect(screen.getByRole('switch', { name: 'Rule on' })).toBeInTheDocument()
  })
  it('shows pass badges only after a run and flags a series with 0', () => {
    setup({
      partCounts: {
        '': { SM: 1, ST: 1 },
        '0': { SM: 2, ST: 0 },
        '1': { SM: 1, ST: 1 },
        '1.0': { SM: 1, ST: 1 },
        '1.1': { SM: 1, ST: 1 },
      },
      selectedSeries: ['SM', 'ST'],
    })
    expect(screen.getByText('SM 2 · ST 0')).toBeInTheDocument()
    expect(screen.getAllByText('2 pass').length).toBeGreaterThan(0)
  })
  it('changes the group mode with the labelled select', async () => {
    const { onChange } = setup()
    const select = screen.getByRole('combobox', { name: 'Group 1 mode' })
    expect(select).toHaveTextContent('At least 1 of these')
    await userEvent.click(select)
    await userEvent.click(await screen.findByRole('option', { name: 'Exactly 1 of these' }))
    expect(
      (onChange.mock.calls[0]?.[0] as GroupNode & { children: GroupNode[] }).children[1]?.mode,
    ).toBe('any_1')
  })
  it('renders a deeply nested tree without failing', () => {
    let node: GroupNode = { type: 'group', mode: 'all', children: [cmp(1)] }
    for (let i = 0; i < 40; i++) node = { type: 'group', mode: 'all', children: [node] }
    const { container } = render(
      <GroupView
        tree={node}
        onChange={vi.fn()}
        lines={new Map()}
        partCounts={undefined}
        selectedSeries={[]}
        outdated={false}
      />,
    )
    // 40 non-root groups + 1 rule
    expect(container.querySelectorAll('[role="switch"]')).toHaveLength(41)
    expect(container.textContent).toContain('Group 1.1.1.1')
  }, 30000)
})
