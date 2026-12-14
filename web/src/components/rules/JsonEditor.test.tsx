import { fireEvent, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { vi } from 'vitest'
import { JsonEditor } from './JsonEditor'
import { cmp, sampleTree } from '@/model/fixtures'
import type { Node } from '@/model/tree'

function setup(tree: Node = sampleTree()) {
  const onApply = vi.fn<(next: Node) => void>()
  const view = render(<JsonEditor tree={tree} onApply={onApply} />)
  return { onApply, view, user: userEvent.setup() }
}
async function open(user: ReturnType<typeof userEvent.setup>) {
  await user.click(screen.getByRole('button', { name: 'Edit as JSON' }))
  return screen.getByRole('textbox', { name: 'Scan as JSON' })
}
const type = (box: HTMLElement, text: string) => {
  fireEvent.change(box, { target: { value: text } })
}

describe('JsonEditor', () => {
  it('opens with the scan as formatted JSON', async () => {
    const tree = sampleTree()
    const { user } = setup(tree)
    const box = await open(user)
    expect(JSON.parse((box as HTMLTextAreaElement).value)).toEqual(tree)
  })
  it('applies a valid edited tree and closes', async () => {
    const { user, onApply } = setup()
    const box = await open(user)
    const edited = { type: 'group', mode: 'any', children: [cmp(5)] }
    type(box, JSON.stringify(edited))
    await user.click(screen.getByRole('button', { name: 'Apply' }))
    expect(onApply).toHaveBeenCalledWith(edited)
    expect(screen.queryByRole('textbox', { name: 'Scan as JSON' })).not.toBeInTheDocument()
  })
  it('closes without applying when the text is unchanged', async () => {
    const { user, onApply } = setup()
    await open(user)
    await user.click(screen.getByRole('button', { name: 'Apply' }))
    expect(onApply).not.toHaveBeenCalled()
  })
  it('keeps the dialog open with a message for text that is not JSON', async () => {
    const { user, onApply } = setup()
    const box = await open(user)
    type(box, '{ nope')
    await user.click(screen.getByRole('button', { name: 'Apply' }))
    expect(screen.getByRole('alert')).toHaveTextContent('That is not valid JSON.')
    expect(onApply).not.toHaveBeenCalled()
    expect(screen.getByRole('textbox', { name: 'Scan as JSON' })).toBeInTheDocument()
  })
  it('refuses a tree the engine would not accept, and never renders the text as markup', async () => {
    const { user, onApply } = setup()
    const box = await open(user)
    type(box, '{"type":"<img src=x onerror=alert(1)>"}')
    await user.click(screen.getByRole('button', { name: 'Apply' }))
    expect(screen.getByRole('alert')).toBeInTheDocument()
    expect(document.querySelector('img')).toBeNull()
    expect(onApply).not.toHaveBeenCalled()
  })
  it('refuses a tree over the 300-part limit', async () => {
    const { user, onApply } = setup()
    const box = await open(user)
    const big = { type: 'group', mode: 'all', children: Array.from({ length: 101 }, () => cmp(1)) }
    type(box, JSON.stringify(big))
    await user.click(screen.getByRole('button', { name: 'Apply' }))
    expect(screen.getByRole('alert')).toHaveTextContent(/300/)
    expect(onApply).not.toHaveBeenCalled()
  })
  it('refuses a top part that is not a rule or a group', async () => {
    const { user, onApply } = setup()
    const box = await open(user)
    type(box, '{"type":"number","value":1}')
    await user.click(screen.getByRole('button', { name: 'Apply' }))
    expect(screen.getByRole('alert')).toHaveTextContent('The top part must be a rule or a group.')
    expect(onApply).not.toHaveBeenCalled()
  })
  it('refuses text that is far too long', async () => {
    const { user, onApply } = setup()
    const box = await open(user)
    type(box, ' '.repeat(1_100_000))
    await user.click(screen.getByRole('button', { name: 'Apply' }))
    expect(screen.getByRole('alert')).toHaveTextContent('That text is too long.')
    expect(onApply).not.toHaveBeenCalled()
  })
  it('keeps unsaved typing when the tree changes elsewhere, and says so', async () => {
    const { user, view } = setup()
    const box = await open(user)
    type(box, '{"half":')
    view.rerender(<JsonEditor tree={cmp(99)} onApply={vi.fn()} />)
    expect(screen.getByRole('textbox', { name: 'Scan as JSON' })).toHaveValue('{"half":')
    expect(screen.getByRole('status')).toHaveTextContent(/changed while this was open/)
  })
  it('does not turn the tree into text while the dialog is closed', () => {
    const { rerender } = render(<JsonEditor tree={sampleTree()} onApply={vi.fn()} />)
    const spy = vi.spyOn(JSON, 'stringify')
    rerender(<JsonEditor tree={sampleTree()} onApply={vi.fn()} />)
    expect(spy.mock.calls.filter((c) => c[2] === 2)).toHaveLength(0)
    spy.mockRestore()
  })
})
