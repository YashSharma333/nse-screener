import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { vi } from 'vitest'
import { AddMenu } from './AddMenu'
import { defaultIndicator } from '@/model/catalog'
import { sampleCatalog } from '@/model/samples/catalog'
import type { GroupNode, Node } from '@/model/tree'

const catalog = sampleCatalog()

beforeAll(() => {
  Element.prototype.scrollIntoView = () => undefined
})

function setup() {
  const onAdd = vi.fn<(node: Node) => void>()
  render(<AddMenu groupPath="" title="All rules" catalog={catalog} saved={[]} onAdd={onAdd} />)
  return { onAdd, user: userEvent.setup() }
}

async function open(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole('button', { name: 'Add to All rules' }))
  return screen.getByRole('combobox', { name: /Search/ })
}

describe('AddMenu (Phase 5B)', () => {
  it('opens with neutral title "Add new rule" and focused search box', async () => {
    const { user } = setup()
    const box = await open(user)
    expect(screen.getByRole('heading', { name: 'Add new rule' })).toBeInTheDocument()
    expect(box).toHaveFocus()
  })

  it('removes "New rule: Price > 0" and "Saved scan:" entries', async () => {
    const { user } = setup()
    await open(user)
    expect(screen.queryByText(/a starting point/i)).not.toBeInTheDocument()
    expect(screen.queryByText(/Saved scan:/i)).not.toBeInTheDocument()
  })

  it('shows exactly one Sub-group entry creating an all group', async () => {
    const { user, onAdd } = setup()
    const box = await open(user)
    await user.type(box, 'sub-group')
    const options = screen.getAllByRole('option')
    expect(options).toHaveLength(1)
    await user.click(options[0] as HTMLElement)
    const group = onAdd.mock.calls[0]?.[0] as GroupNode
    expect(group.type).toBe('group')
    expect(group.mode).toBe('all')
    expect(group.children).toHaveLength(1)
  })

  it('lists Index names only (no OHLC suffix) defaulting to close', async () => {
    const { user, onAdd } = setup()
    const box = await open(user)
    await user.type(box, 'NIFTY 500')
    const options = screen.getAllByRole('option')
    expect(options).toHaveLength(1)
    expect(options[0]).toHaveTextContent('NIFTY 500')
    await user.click(options[0] as HTMLElement)
    expect(onAdd).toHaveBeenCalledWith({
      type: 'compare',
      op: '>',
      left: { type: 'index', index: 'NIFTY 500', name: 'close' },
      right: { type: 'number', value: 0 },
    })
  })

  it('lists RSI as "RSI: Relative Strength Index" and shows "Nothing matches" for "zzz"', async () => {
    const { user } = setup()
    const box = await open(user)
    await user.type(box, 'rsi')
    const options = screen.getAllByRole('option')
    expect(options).toHaveLength(1)
    expect(options[0]).toHaveTextContent('RSI: Relative Strength Index')
    await user.clear(box)
    await user.type(box, 'zzz')
    expect(screen.queryAllByRole('option')).toHaveLength(0)
    expect(screen.getByText('Nothing matches')).toBeInTheDocument()
  })

  it('removes "over n days" wording from Math window stats', async () => {
    const { user } = setup()
    const box = await open(user)
    await user.type(box, 'over n days')
    expect(screen.queryAllByRole('option')).toHaveLength(0)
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

  it('works from keyboard alone and ignores IME composition', async () => {
    const { user, onAdd } = setup()
    await user.tab()
    expect(screen.getByRole('button', { name: 'Add to All rules' })).toHaveFocus()
    await user.keyboard('{Enter}')
    const box = screen.getByRole('combobox')
    expect(box).toHaveFocus()
    await user.type(box, 'sma')
    fireEvent.keyDown(box, { key: 'Enter', isComposing: true })
    expect(onAdd).not.toHaveBeenCalled()
    fireEvent.keyDown(box, { key: 'Enter' })
    expect(onAdd).toHaveBeenCalledTimes(1)
  })
})
