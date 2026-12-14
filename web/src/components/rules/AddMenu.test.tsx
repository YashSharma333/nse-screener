import { fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { vi } from 'vitest'
import { AddMenu, type SavedChoice } from './AddMenu'
import { defaultIndicator } from '@/model/catalog'
import { cmp } from '@/model/fixtures'
import { sampleCatalog } from '@/model/samples/catalog'
import { parseTree, type GroupNode, type Node } from '@/model/tree'

vi.mock('@/model/tree', async (orig) => {
  const real = await orig<typeof import('@/model/tree')>()
  return { ...real, parseTree: vi.fn(real.parseTree) }
})

const catalog = sampleCatalog()
const saved: SavedChoice[] = [
  {
    id: 'lib-1',
    name: 'Momentum <b>x</b>',
    source: 'Library',
    condition: { type: 'group', mode: 'all', children: [cmp(7)] },
  },
  { id: 'my-1', name: 'Mine', source: 'My scans', condition: cmp(9) },
  { id: 'bad', name: 'Broken', source: 'Library', condition: { type: 'nope' } },
]

beforeAll(() => {
  Element.prototype.scrollIntoView = () => undefined
})

function setup(list: SavedChoice[] = saved) {
  const onAdd = vi.fn<(node: Node) => void>()
  render(<AddMenu groupPath="" title="All rules" catalog={catalog} saved={list} onAdd={onAdd} />)
  return { onAdd, user: userEvent.setup() }
}
async function open(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole('button', { name: 'Add to All rules' }))
  return screen.getByRole('combobox', { name: /Search/ })
}

describe('AddMenu', () => {
  it('opens with the search box focused', async () => {
    const { user } = setup()
    const box = await open(user)
    expect(box).toHaveFocus()
  })
  it('lists exactly the RSI entry for "rsi" and says "Nothing matches" for "zzz"', async () => {
    const { user } = setup()
    const box = await open(user)
    await user.type(box, 'rsi')
    const options = screen.getAllByRole('option')
    expect(options).toHaveLength(1)
    expect(options[0]).toHaveTextContent(/RSI/)
    await user.clear(box)
    await user.type(box, 'zzz')
    expect(screen.queryAllByRole('option')).toHaveLength(0)
    expect(screen.getByText('Nothing matches')).toBeInTheDocument()
  })
  it('matches case-insensitively', async () => {
    const { user } = setup()
    const box = await open(user)
    await user.type(box, 'MACD')
    expect(screen.getAllByRole('option')).toHaveLength(1)
  })
  it('picking SMA inserts a compare SMA > 0', async () => {
    const { user, onAdd } = setup()
    const box = await open(user)
    await user.type(box, 'sma')
    await user.click(screen.getByRole('option', { name: /SMA/ }))
    expect(onAdd).toHaveBeenCalledWith({
      type: 'compare',
      op: '>',
      left: defaultIndicator('sma', catalog),
      right: { type: 'number', value: 0 },
    })
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
  })
  it('a price pick becomes "<price> > 0"', async () => {
    const { user, onAdd } = setup()
    const box = await open(user)
    await user.type(box, 'volume')
    await user.click(screen.getByRole('option', { name: /Volume/ }))
    expect(onAdd.mock.calls[0]?.[0]).toMatchObject({
      type: 'compare',
      left: { type: 'field', name: 'volume' },
    })
  })
  it('offers the four group modes; "At least two" makes an any_2 group with two starter rules', async () => {
    const { user, onAdd } = setup()
    const box = await open(user)
    await user.type(box, 'sub-group')
    expect(screen.getAllByRole('option')).toHaveLength(4)
    await user.click(screen.getByRole('option', { name: /At least 2/ }))
    const group = onAdd.mock.calls[0]?.[0] as GroupNode
    expect(group.mode).toBe('any_2')
    expect(group.children).toHaveLength(2)
    expect(group.children[0]).toMatchObject({ type: 'compare', op: '>' })
  })
  it('a plain sub-group has one starter rule; "New rule" is a close-style starter compare', async () => {
    const { user, onAdd } = setup()
    let box = await open(user)
    await user.type(box, 'sub-group')
    await user.click(screen.getByRole('option', { name: /All of these/ }))
    expect((onAdd.mock.calls[0]?.[0] as GroupNode).children).toHaveLength(1)
    box = await open(user)
    await user.type(box, 'new rule')
    await user.click(screen.getByRole('option'))
    expect(onAdd.mock.calls[1]?.[0]).toEqual({
      type: 'compare',
      op: '>',
      left: { type: 'field', name: 'close' },
      right: { type: 'number', value: 0 },
    })
  })
  it('inserts a saved scan as a labelled deep copy and skips unreadable ones', async () => {
    const { user, onAdd } = setup()
    const box = await open(user)
    await user.type(box, 'saved scan')
    expect(screen.getAllByRole('option')).toHaveLength(2) // the broken one is left out
    await user.click(screen.getByRole('option', { name: /Momentum/ }))
    const node = onAdd.mock.calls[0]?.[0] as GroupNode
    expect(node.type).toBe('group')
    expect(node.label).toBe('Momentum <b>x</b>')
    expect(node.children[0]).toEqual(cmp(7))
    expect(node).not.toBe(saved[0]?.condition)
    expect(node.children[0]).not.toBe((saved[0]?.condition as GroupNode).children[0])
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
  })
  it('wraps a saved scan that is a single rule in a group named after it', async () => {
    const { user, onAdd } = setup()
    const box = await open(user)
    await user.type(box, 'mine')
    await user.click(screen.getByRole('option', { name: /Mine/ }))
    expect(onAdd.mock.calls[0]?.[0]).toEqual({
      type: 'group',
      mode: 'all',
      label: 'Mine',
      children: [cmp(9)],
    })
  })
  it('shows a saved scan name as text, never as markup', async () => {
    const { user } = setup()
    const box = await open(user)
    await user.type(box, 'saved scan')
    const dialog = screen.getByRole('dialog')
    expect(within(dialog).getByText(/Momentum <b>x<\/b>/)).toBeInTheDocument()
    expect(dialog.querySelector('b')).toBeNull()
  })
  it('works from the keyboard alone: Tab to +, Enter, type, arrow down, Enter', async () => {
    const { user, onAdd } = setup()
    await user.tab()
    expect(screen.getByRole('button', { name: 'Add to All rules' })).toHaveFocus()
    await user.keyboard('{Enter}')
    expect(screen.getByRole('combobox')).toHaveFocus()
    await user.keyboard('sma{ArrowDown}{Enter}')
    expect(onAdd).toHaveBeenCalledTimes(1)
    expect(onAdd.mock.calls[0]?.[0]).toMatchObject({ type: 'compare', left: { name: 'sma' } })
  })
  it('arrow keys move through several matches and Escape closes without adding', async () => {
    const { user, onAdd } = setup()
    const box = await open(user)
    await user.type(box, 'ma')
    const options = screen.getAllByRole('option')
    expect(options.length).toBeGreaterThan(1)
    expect(options[0]).toHaveAttribute('aria-selected', 'true')
    await user.keyboard('{ArrowDown}')
    expect(screen.getAllByRole('option')[1]).toHaveAttribute('aria-selected', 'true')
    await user.keyboard('{ArrowUp}{ArrowUp}')
    expect(screen.getAllByRole('option')[0]).toHaveAttribute('aria-selected', 'true')
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument()
    expect(onAdd).not.toHaveBeenCalled()
  })

  it('does no work for a closed menu: saved scans are only read when it opens', async () => {
    vi.mocked(parseTree).mockClear()
    const { user } = setup()
    expect(vi.mocked(parseTree)).not.toHaveBeenCalled()
    await open(user)
    expect(vi.mocked(parseTree)).toHaveBeenCalled()
  })
  it('skips group modes it has no words for', async () => {
    const onAdd = vi.fn<(node: Node) => void>()
    const odd = { ...catalog, group_modes: [...catalog.group_modes, 'weird_mode'] }
    render(<AddMenu groupPath="" title="All rules" catalog={odd} saved={[]} onAdd={onAdd} />)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Add to All rules' }))
    await user.type(screen.getByRole('combobox'), 'sub-group')
    expect(screen.getAllByRole('option')).toHaveLength(4)
    expect(screen.queryByText(/undefined|weird/)).not.toBeInTheDocument()
  })
  it('ignores Enter while an input method is composing', async () => {
    const { user, onAdd } = setup()
    const box = await open(user)
    await user.type(box, 'sma')
    fireEvent.keyDown(box, { key: 'Enter', isComposing: true })
    expect(onAdd).not.toHaveBeenCalled()
    fireEvent.keyDown(box, { key: 'Enter' })
    expect(onAdd).toHaveBeenCalledTimes(1)
  })
  it('Home and End jump to the first and last match, and aria-expanded tells the truth', async () => {
    const { user } = setup()
    const box = await open(user)
    expect(box).toHaveAttribute('aria-expanded', 'true')
    await user.type(box, 'ma')
    const count = screen.getAllByRole('option').length
    fireEvent.keyDown(box, { key: 'End' })
    expect(screen.getAllByRole('option')[count - 1]).toHaveAttribute('aria-selected', 'true')
    ;(box as HTMLInputElement).setSelectionRange(0, 0)
    fireEvent.keyDown(box, { key: 'Home' })
    expect(screen.getAllByRole('option')[0]).toHaveAttribute('aria-selected', 'true')
    await user.clear(box)
    await user.type(box, 'zzz')
    expect(box).toHaveAttribute('aria-expanded', 'false')
  })
  it('ignores Enter with keyCode 229 (Safari composition)', async () => {
    const { user, onAdd } = setup()
    const box = await open(user)
    await user.type(box, 'sma')
    fireEvent.keyDown(box, { key: 'Enter', keyCode: 229 })
    expect(onAdd).not.toHaveBeenCalled()
  })
  it('Home and End move the caret inside typed text and only jump when the caret is at the edge', async () => {
    const { user } = setup()
    const box = (await open(user)) as HTMLInputElement
    await user.type(box, 'ma')
    const options = () => screen.getAllByRole('option')
    const last = options().length - 1
    box.setSelectionRange(1, 1) // caret in the middle: the keys belong to the text
    fireEvent.keyDown(box, { key: 'End' })
    expect(options()[last]).toHaveAttribute('aria-selected', 'false')
    fireEvent.keyDown(box, { key: 'Home' })
    expect(options()[0]).toHaveAttribute('aria-selected', 'true') // still the first, unchanged
    box.setSelectionRange(2, 2) // caret at the end
    fireEvent.keyDown(box, { key: 'End' })
    expect(options()[last]).toHaveAttribute('aria-selected', 'true')
    box.setSelectionRange(1, 1)
    fireEvent.keyDown(box, { key: 'Home' })
    expect(options()[last]).toHaveAttribute('aria-selected', 'true') // Home with the caret inside does not jump
  })
  it('cuts a long saved-scan name by characters, never inside an emoji', async () => {
    const onAdd = vi.fn()
    const saved = [
      {
        id: 'lib-1',
        name: '😀'.repeat(250),
        source: 'Library' as const,
        condition: cmp(1),
      },
    ]
    render(
      <AddMenu
        groupPath=""
        title="All rules"
        catalog={sampleCatalog()}
        saved={saved}
        onAdd={onAdd}
      />,
    )
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Add to All rules' }))
    await user.click(
      screen.getAllByRole('option').find((o) => /😀/u.test(o.textContent)) as HTMLElement,
    )
    const added = onAdd.mock.calls[0]?.[0] as { label?: string }
    expect(Array.from(added.label ?? '')).toHaveLength(200)
    expect(added.label).not.toMatch(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])/)
  }, 30000)
})
