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
  it('refuses a file over 1 MB without reading it', async () => {
    const user = userEvent.setup()
    render(<ImportDialog open onOpenChange={vi.fn()} />)
    const text = vi.fn(() => Promise.resolve(good))
    const file = new File(['x'], 'big.json', { type: 'application/json' })
    Object.assign(file, { text })
    Object.defineProperty(file, 'size', { value: 1_000_001 })
    await user.upload(screen.getByLabelText(/choose a json file/i), file)
    await user.click(screen.getByRole('button', { name: 'Import' }))
    expect(screen.getByRole('alert')).toHaveTextContent('That file is too large for a scan')
    expect(text).not.toHaveBeenCalled()
  })
  it('says a chosen file replaces pasted text', () => {
    render(<ImportDialog open onOpenChange={vi.fn()} />)
    expect(screen.getByText(/replaces any pasted text/i)).toBeInTheDocument()
  })
  it('says how many scans a backup added', async () => {
    const backup = JSON.stringify({ version: 1, scans: [JSON.parse(good), JSON.parse(good)] })
    const user = userEvent.setup()
    render(<ImportDialog open onOpenChange={vi.fn()} />)
    await user.click(screen.getByLabelText(/paste/i))
    await user.paste(backup)
    await user.click(screen.getByRole('button', { name: 'Import' }))
    expect(push).toHaveBeenCalledWith('success', 'Imported 2 scans')
  })

  async function tryText(text: string) {
    const user = userEvent.setup()
    const onOpenChange = vi.fn()
    render(<ImportDialog open onOpenChange={onOpenChange} />)
    await user.click(screen.getByLabelText(/paste/i))
    await user.paste(text)
    await user.click(screen.getByRole('button', { name: 'Import' }))
    return onOpenChange
  }
  const rule = (extra: object = {}) => ({
    type: 'compare',
    op: '>',
    left: { type: 'field', name: 'close' },
    right: { type: 'number', value: 1 },
    ...extra,
  })

  it('refuses a file over 1 MB before reading or parsing it', async () => {
    const parse = vi.spyOn(JSON, 'parse')
    const user = userEvent.setup()
    const onOpenChange = vi.fn()
    render(<ImportDialog open onOpenChange={onOpenChange} />)
    const big = new File(['x'.repeat(1_000_001)], 'big.json', { type: 'application/json' })
    const read = vi.fn(() => Promise.resolve('{}'))
    Object.assign(big, { text: read })
    await user.upload(screen.getByLabelText(/choose a json file/i), big)
    await user.click(screen.getByRole('button', { name: 'Import' }))
    expect(screen.getByRole('alert')).toHaveTextContent('That file is too large for a scan')
    expect(read).not.toHaveBeenCalled()
    expect(parse).not.toHaveBeenCalled()
    expect(onOpenChange).not.toHaveBeenCalled()
    parse.mockRestore()
  })
  it('refuses pasted text over 1 MB the same way', async () => {
    const onOpenChange = await tryText(' '.repeat(1_000_001))
    expect(screen.getByRole('alert')).toHaveTextContent('That file is too large for a scan')
    expect(onOpenChange).not.toHaveBeenCalled()
  }, 30000)
  it('names the 300-part limit for a bigger tree', async () => {
    const tree = { type: 'group', mode: 'all', children: Array.from({ length: 101 }, () => rule()) }
    await tryText(JSON.stringify(tree))
    expect(screen.getByRole('alert')).toHaveTextContent('300')
  })
  it('does not gate on the strategy file version', async () => {
    const file = { name: 'Lib', version: '9.0', entry: { condition: rule() } }
    const onOpenChange = await tryText(JSON.stringify(file))
    expect(onOpenChange).toHaveBeenCalledWith(false)
    expect(push).toHaveBeenCalledWith('success', expect.stringContaining('Lib'))
  })
  it('names the place of a wrong-typed enabled flag', async () => {
    const tree = { type: 'group', mode: 'all', children: [rule(), rule({ enabled: 'no' })] }
    const onOpenChange = await tryText(JSON.stringify(tree))
    expect(screen.getByRole('alert')).toHaveTextContent(/At 1:.*enabled/)
    expect(onOpenChange).not.toHaveBeenCalled()
  })
})
