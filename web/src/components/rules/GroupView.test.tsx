import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { vi } from 'vitest'
import { GroupView, type GroupViewProps } from './GroupView'
import { __resetClipboardForTests } from '@/model/clipboard'
import { cmp, sampleTree } from '@/model/fixtures'
import { sampleCatalog } from '@/model/samples/catalog'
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
  it('changes the group mode and polarity with the two header selects', async () => {
    const { onChange } = setup()
    const select = screen.getByRole('combobox', { name: 'Group 1 mode' })
    expect(select).toHaveTextContent('any 1')
    await userEvent.click(select)
    await userEvent.click(await screen.findByRole('option', { name: 'any 2' }))
    expect(
      (onChange.mock.calls[0]?.[0] as GroupNode & { children: GroupNode[] }).children[1]?.mode,
    ).toBe('any_2')

    const polarity = screen.getByRole('combobox', { name: 'Group 1 polarity' })
    expect(polarity).toHaveTextContent('passes')
    await userEvent.click(polarity)
    await userEvent.click(await screen.findByRole('option', { name: 'fails' }))
    expect(
      (onChange.mock.calls[1]?.[0] as GroupNode & { children: GroupNode[] }).children[1]?.negate,
    ).toBe(true)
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

describe('GroupView editing', { timeout: 30000 }, () => {
  const edit = { catalog: sampleCatalog(), saved: [] }
  beforeEach(() => {
    __resetClipboardForTests()
  })
  function editable(over: Partial<GroupViewProps> = {}) {
    return setup({ edit, ...over })
  }

  it('shows plain words only, no + and no paste, when the scan is not editable', () => {
    setup()
    expect(screen.queryByRole('button', { name: /Add to/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Paste/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Operator/ })).not.toBeInTheDocument()
  })
  it('keeps the plain-English text and adds clickable words when editable', () => {
    editable()
    expect(screen.getByText('close is above 1')).toBeInTheDocument()
    expect(screen.getAllByRole('button', { name: /^Operator/ })).toHaveLength(3)
  })
  it('editing a number word replaces exactly that rule through onChange', async () => {
    const { onChange } = editable()
    await userEvent.click(
      screen.getAllByRole('button', { name: /Right number: 3/ })[0] as HTMLElement,
    )
    const input = screen.getByRole('textbox')
    await userEvent.clear(input)
    await userEvent.type(input, '30{Enter}')
    const next = onChange.mock.calls[0]?.[0] as GroupNode
    expect(((next.children[1] as GroupNode).children[1] as ReturnType<typeof cmp>).right).toEqual({
      type: 'number',
      value: 30,
    })
    expect(next.children[0]).toEqual(cmp(1))
  })
  it('has a + and a paste button at the end of every group', () => {
    editable()
    for (const t of ['All rules', 'Group 1']) {
      expect(screen.getByRole('button', { name: `Add to ${t}` })).toBeInTheDocument()
      expect(screen.getByRole('button', { name: `Paste into ${t}` })).toBeInTheDocument()
    }
  })
  it('adds a new rule at the end of the group whose + was used', async () => {
    const { onChange } = editable()
    await userEvent.click(screen.getByRole('button', { name: 'Add to Group 1' }))
    await userEvent.type(screen.getByRole('combobox'), 'new rule')
    await userEvent.keyboard('{Enter}')
    const next = onChange.mock.calls[0]?.[0] as GroupNode
    const inner = next.children[1] as GroupNode
    expect(inner.children).toHaveLength(3)
    expect(inner.children[2]).toMatchObject({ type: 'compare', op: '>' })
    expect(next.children).toHaveLength(2)
  })
  it('copy then paste duplicates a rule at the end of a group', async () => {
    const { onChange } = editable()
    await userEvent.click(screen.getByRole('button', { name: 'Copy Rule 0' }))
    await userEvent.click(screen.getByRole('button', { name: 'Paste into Group 1' }))
    const next = onChange.mock.calls[0]?.[0] as GroupNode
    const inner = next.children[1] as GroupNode
    expect(inner.children).toHaveLength(3)
    expect(inner.children[2]).toEqual(cmp(1))
  })
  it('copies a whole group too', async () => {
    const { onChange } = editable()
    await userEvent.click(screen.getByRole('button', { name: 'Copy Group 1' }))
    await userEvent.click(screen.getByRole('button', { name: 'Paste into All rules' }))
    const next = onChange.mock.calls[0]?.[0] as GroupNode
    expect(next.children).toHaveLength(3)
    expect(next.children[2]).toEqual(next.children[1])
  })
  it('a paste that is not a rule shows a fixed message and changes nothing', async () => {
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: vi.fn(), readText: () => Promise.resolve('{"type":"nope"} <script>') },
    })
    const { onChange } = editable()
    await userEvent.click(screen.getByRole('button', { name: 'Paste into All rules' }))
    expect(await screen.findByText('That is not a rule from this app.')).toBeInTheDocument()
    expect(screen.queryByText(/nope/)).not.toBeInTheDocument()
    expect(onChange).not.toHaveBeenCalled()
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: undefined })
  })
  it('a pasted number shows "Only rules and groups can be pasted here."', async () => {
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: vi.fn(), readText: () => Promise.resolve('{"type":"number","value":3}') },
    })
    const { onChange } = editable()
    await userEvent.click(screen.getByRole('button', { name: 'Paste into All rules' }))
    expect(await screen.findByText('Only rules and groups can be pasted here.')).toBeInTheDocument()
    expect(onChange).not.toHaveBeenCalled()
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: undefined })
  })
  it('refuses a paste or an add that would pass 300 parts, and changes nothing', async () => {
    // 57 rules of 5 parts + 4 rules of 3 parts + the group = 298 parts: one more rule (3) makes 301
    const field = { type: 'field', name: 'close' } as const
    const big = (): ReturnType<typeof cmp> => ({
      ...cmp(1),
      left: { type: 'math', op: '+', left: field, right: field },
    })
    const full: GroupNode = {
      type: 'group',
      mode: 'all',
      children: [...Array.from({ length: 57 }, big), ...Array.from({ length: 4 }, () => cmp(1))],
    }
    const { onChange } = editable({ tree: full })
    await userEvent.click(screen.getAllByRole('button', { name: /^Copy Rule 0/ })[0] as HTMLElement)
    await userEvent.click(screen.getByRole('button', { name: 'Paste into All rules' }))
    expect(await screen.findByText(/at most 300 parts/)).toBeInTheDocument()
    expect(onChange).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Add to All rules' }))
    await userEvent.type(screen.getByRole('combobox'), 'new rule')
    await userEvent.keyboard('{Enter}')
    expect(onChange).not.toHaveBeenCalled()
  })

  it('keeps the notice line mounted (empty) so a screen reader hears later messages', () => {
    editable()
    expect(screen.getByRole('status')).toBeEmptyDOMElement()
  })
  it('disables Paste while a paste is pending and pastes onto the latest tree', async () => {
    let release: (text: string) => void = () => undefined
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: {
        writeText: vi.fn(),
        readText: () => new Promise<string>((resolve) => (release = resolve)),
      },
    })
    const seen: GroupNode[] = []
    function Host() {
      const [tree, setTree] = useState<GroupNode>(sampleTree())
      return (
        <GroupView
          tree={tree}
          onChange={(next) => {
            seen.push(next as GroupNode)
            setTree(next as GroupNode)
          }}
          lines={new Map()}
          partCounts={undefined}
          selectedSeries={[]}
          outdated={false}
          edit={edit}
        />
      )
    }
    render(<Host />)
    const paste = screen.getByRole('button', { name: 'Paste into All rules' })
    await userEvent.click(paste)
    expect(paste).toBeDisabled()
    // an edit while the clipboard is being read
    await userEvent.click(screen.getByRole('switch', { name: 'Rule 0 on' }))
    await act(async () => {
      release(JSON.stringify(cmp(9)))
      await Promise.resolve()
    })
    const last = seen[seen.length - 1] as GroupNode
    expect(last.children).toHaveLength(3)
    expect(last.children[0]).toHaveProperty('enabled', false) // the edit was not overwritten
    expect(last.children[2]).toEqual(cmp(9))
    expect(screen.getByRole('button', { name: 'Paste into All rules' })).toBeEnabled()
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: undefined })
  })
})

describe('GroupView check messages and row buttons', { timeout: 30000 }, () => {
  const edit = { catalog: sampleCatalog(), saved: [] }
  it('outlines a rule that has an error and shows the message under it', () => {
    setup({ errorsByPath: { '1.0': ['RSI length must be 2 or more'] } })
    const message = screen.getByText(/RSI length must be 2 or more/)
    expect(message.closest('[data-invalid]')).not.toBeNull()
    expect(screen.getByText('close is above 3').closest('[data-invalid]')).toBeNull()
  })
  it('shows an error about the whole condition above the group', () => {
    setup({ rootErrors: ['Every rule is switched off'] })
    const alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent('Every rule is switched off')
    const heading = screen.getByRole('heading', { name: 'All rules' })
    expect(alert.compareDocumentPosition(heading) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })
  it('adds a note from the 💬 button and shows it under the rule', async () => {
    const { onChange } = setup({ edit })
    await userEvent.click(screen.getByRole('button', { name: 'Note for Rule 0' }))
    await userEvent.type(screen.getByRole('textbox', { name: /Note/ }), 'why I added this')
    await userEvent.click(screen.getByRole('button', { name: 'Save note' }))
    const next = onChange.mock.calls[0]?.[0] as GroupNode
    expect(next.children[0]).toHaveProperty('note', 'why I added this')
  })
  it('shows an existing note as text', () => {
    setup({
      edit,
      tree: { type: 'group', mode: 'all', children: [cmp(1, { note: '<b>keep</b>' })] },
    })
    expect(screen.getByText(/<b>keep<\/b>/)).toBeInTheDocument()
  })
  it('refuses a 201-character note and keeps the editor open', async () => {
    const { onChange } = setup({ edit })
    await userEvent.click(screen.getByRole('button', { name: 'Note for Rule 0' }))
    await userEvent.click(screen.getByRole('textbox', { name: /Note/ }))
    await userEvent.paste('x'.repeat(201))
    await userEvent.click(screen.getByRole('button', { name: 'Save note' }))
    expect(screen.getByText('A note can have at most 200 characters.')).toBeInTheDocument()
    expect(screen.getByText('201 / 200')).toBeInTheDocument()
    expect(onChange).not.toHaveBeenCalled()
  })
  it('duplicates a rule right after itself', async () => {
    const { onChange } = setup({ edit })
    await userEvent.click(screen.getByRole('button', { name: 'Duplicate Rule 0' }))
    const next = onChange.mock.calls[0]?.[0] as GroupNode
    expect(next.children).toHaveLength(3)
    expect(next.children[1]).toEqual(next.children[0])
  })
  it('deletes a rule without asking, and says why the last one of a group stays', async () => {
    const { onChange } = setup({ edit })
    await userEvent.click(screen.getByRole('button', { name: 'Delete Rule 0' }))
    expect((onChange.mock.calls[0]?.[0] as GroupNode).children).toHaveLength(1)
  })
  it('keeps the last rule of a group and says so', async () => {
    const { onChange } = setup({
      edit,
      tree: { type: 'group', mode: 'all', children: [cmp(1)] },
    })
    await userEvent.click(screen.getByRole('button', { name: 'Delete Rule 0' }))
    expect(onChange).not.toHaveBeenCalled()
    expect(screen.getByRole('status')).toHaveTextContent('A group needs at least one rule.')
  })
  it('moves a rule down from the keyboard menu: order becomes [1, 0]', async () => {
    const { onChange } = setup({ edit })
    await userEvent.click(screen.getByRole('button', { name: 'Move Rule 0' }))
    await userEvent.click(screen.getByRole('menuitem', { name: 'Move down' }))
    const next = onChange.mock.calls[0]?.[0] as GroupNode
    expect(next.children[0]?.type).toBe('group')
    expect(next.children[1]).toEqual(cmp(1))
  })
  it('cannot move the first rule up or the last one down', async () => {
    setup({ edit })
    await userEvent.click(screen.getByRole('button', { name: 'Move Rule 0' }))
    expect(screen.getByRole('menuitem', { name: 'Move up' })).toHaveAttribute(
      'aria-disabled',
      'true',
    )
    expect(screen.getByRole('menuitem', { name: 'Move down' })).not.toHaveAttribute('aria-disabled')
  })
  it('has no row buttons when the scan is not editable', () => {
    setup()
    expect(screen.queryByRole('button', { name: /Note for/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Delete/ })).not.toBeInTheDocument()
  })
})

describe('GroupView problem messages and paste guards', () => {
  const tree = sampleTree()
  const base = {
    tree,
    onChange: vi.fn(),
    lines: new Map<string, string>(),
    partCounts: undefined,
    selectedSeries: [] as string[],
    outdated: false,
  }
  it('announces a rule problem as an alert and shows a repeated message twice without a key clash', () => {
    const spy = vi.spyOn(console, 'error').mockImplementation(() => undefined)
    render(<GroupView {...base} errorsByPath={{ '0': ['Same words', 'Same words'] }} />)
    expect(screen.getAllByRole('alert')).toHaveLength(2)
    expect(spy).not.toHaveBeenCalled()
    spy.mockRestore()
  })
  function slowClipboard(ms: number) {
    const readText = vi.fn(
      () =>
        new Promise<string>((resolve) => {
          setTimeout(() => {
            resolve(JSON.stringify({ nse: 'rule', version: 1, node: cmp(9) }))
          }, ms)
        }),
    )
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { readText, writeText: vi.fn() },
    })
    return readText
  }
  it('two clicks on Paste in the same tick read the clipboard once', async () => {
    const read = slowClipboard(20)
    const onChange = vi.fn()
    render(
      <GroupView {...base} onChange={onChange} edit={{ catalog: sampleCatalog(), saved: [] }} />,
    )
    const button = screen.getByRole('button', { name: 'Paste into All rules' })
    act(() => {
      button.click()
      button.click()
    })
    await waitFor(() => {
      expect(onChange).toHaveBeenCalledTimes(1)
    })
    expect(read).toHaveBeenCalledTimes(1)
  })
  it('a paste that lands after the view was removed changes nothing', async () => {
    slowClipboard(150)
    const onChange = vi.fn()
    const view = render(
      <GroupView {...base} onChange={onChange} edit={{ catalog: sampleCatalog(), saved: [] }} />,
    )
    act(() => {
      screen.getByRole('button', { name: 'Paste into All rules' }).click()
    })
    view.unmount()
    await act(async () => {
      await new Promise((r) => setTimeout(r, 300))
    })
    expect(onChange).not.toHaveBeenCalled()
  })
})
