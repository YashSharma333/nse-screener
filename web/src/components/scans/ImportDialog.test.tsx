import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, vi } from 'vitest'
import { __resetForTests } from '@/store/myScans'
import { ImportDialog } from './ImportDialog'

const push = vi.fn()
vi.mock('@/hooks/useMessages', () => ({ useMessages: () => ({ push }) }))

const good = JSON.stringify({
  name: 'Imp',
  description: '',
  entry: {
    condition: {
      type: 'compare',
      op: '>',
      left: { type: 'field', name: 'close' },
      right: { type: 'number', value: 1 },
    },
  },
})

beforeEach(() => {
  localStorage.clear()
  __resetForTests()
  push.mockClear()
})

describe('ImportDialog', () => {
  it('shows the message for invalid JSON and stays open', async () => {
    const onOpenChange = vi.fn()
    const user = userEvent.setup()
    render(<ImportDialog open onOpenChange={onOpenChange} />)
    await user.click(screen.getByLabelText(/paste/i))
    await user.paste('not json')
    await user.click(screen.getByRole('button', { name: 'Import' }))
    expect(screen.getByRole('alert')).toHaveTextContent('not valid JSON')
    expect(onOpenChange).not.toHaveBeenCalled()
  })
  it('imports pasted JSON, closes and confirms', async () => {
    const onOpenChange = vi.fn()
    const user = userEvent.setup()
    render(<ImportDialog open onOpenChange={onOpenChange} />)
    await user.click(screen.getByLabelText(/paste/i))
    await user.paste(good)
    await user.click(screen.getByRole('button', { name: 'Import' }))
    expect(onOpenChange).toHaveBeenCalledWith(false)
    expect(push).toHaveBeenCalledWith('success', expect.stringContaining('Imp'))
  })
  it('reads a chosen file', async () => {
    const onOpenChange = vi.fn()
    const user = userEvent.setup()
    render(<ImportDialog open onOpenChange={onOpenChange} />)
    const file = new File([good], 'x.json', { type: 'application/json' })
    Object.assign(file, { text: () => Promise.resolve(good) })
    await user.upload(screen.getByLabelText(/choose a json file/i), file)
    await user.click(screen.getByRole('button', { name: 'Import' }))
    expect(onOpenChange).toHaveBeenCalledWith(false)
  })
  it('asks for something to import when empty', async () => {
    const user = userEvent.setup()
    render(<ImportDialog open onOpenChange={vi.fn()} />)
    await user.click(screen.getByRole('button', { name: 'Import' }))
    expect(screen.getByRole('alert')).toHaveTextContent(/choose a file or paste/i)
  })
})
