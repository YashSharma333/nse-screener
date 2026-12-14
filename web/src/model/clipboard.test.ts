import { afterEach, beforeEach, vi } from 'vitest'
import { __resetClipboardForTests, copyNode, pasteNode } from './clipboard'
import { cmp } from './fixtures'
import type { Node } from './tree'

const NOT_OURS = 'That is not a rule from this app.'

function mockClipboard(text: string | Error) {
  const writeText = vi.fn<(text: string) => Promise<void>>(() => Promise.resolve())
  const readText = vi.fn(() =>
    text instanceof Error ? Promise.reject(text) : Promise.resolve(text),
  )
  Object.defineProperty(navigator, 'clipboard', {
    configurable: true,
    value: { writeText, readText },
  })
  return { writeText, readText }
}

beforeEach(() => {
  __resetClipboardForTests()
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: undefined })
})
afterEach(() => {
  Object.defineProperty(navigator, 'clipboard', { configurable: true, value: undefined })
})

describe('copyNode and pasteNode', () => {
  it('copy then paste returns an equal copy (in-memory slot when there is no Clipboard API)', async () => {
    const rule = cmp(5, { note: 'mine' })
    await copyNode(rule)
    const pasted = await pasteNode()
    expect(pasted).toEqual({ ok: true, node: rule })
    expect(pasted.ok && pasted.node).not.toBe(rule)
  })
  it('writes the wrapper to the system clipboard', async () => {
    const { writeText } = mockClipboard('')
    const rule = cmp(2)
    await copyNode(rule)
    expect(JSON.parse(writeText.mock.calls[0]?.[0] ?? '')).toEqual({
      nse: 'rule',
      version: 1,
      node: rule,
    })
  })
  it('accepts the wrapper and a bare node from the system clipboard', async () => {
    const rule = cmp(3)
    mockClipboard(JSON.stringify({ nse: 'rule', version: 1, node: rule }))
    expect(await pasteNode()).toEqual({ ok: true, node: rule })
    mockClipboard(JSON.stringify(rule))
    expect(await pasteNode()).toEqual({ ok: true, node: rule })
  })
  it('falls back to the in-memory slot when reading is refused', async () => {
    const { readText } = mockClipboard(new Error('denied'))
    await copyNode(cmp(4))
    expect(await pasteNode()).toEqual({ ok: true, node: cmp(4) })
    expect(readText).toHaveBeenCalled()
  })
  it('says there is nothing to paste when the clipboard is empty', async () => {
    mockClipboard('')
    expect(await pasteNode()).toEqual({ ok: false, message: 'There is nothing to paste yet.' })
  })
  it('refuses text that is not a rule, with a fixed message that never repeats the text', async () => {
    for (const text of [
      'hello <b>world</b>',
      '{"type":"nope"}',
      '[1,2]',
      'null',
      '{"nse":"rule"}',
    ]) {
      mockClipboard(text)
      const result = await pasteNode()
      expect(result).toEqual({ ok: false, message: NOT_OURS })
    }
  })
  it('refuses a rule from a newer version', async () => {
    mockClipboard(JSON.stringify({ nse: 'rule', version: 2, node: cmp(1) }))
    const result = await pasteNode()
    expect(result.ok).toBe(false)
    expect(!result.ok && result.message).toBe('That rule is from a newer version of this app.')
  })
  it('refuses a number (only rules and groups can be pasted)', async () => {
    const num: Node = { type: 'number', value: 3 }
    mockClipboard(JSON.stringify(num))
    expect(await pasteNode()).toEqual({
      ok: false,
      message: 'Only rules and groups can be pasted here.',
    })
  })
  it('refuses a tree over the 300-part limit and huge text', async () => {
    const big: Node = {
      type: 'group',
      mode: 'all',
      children: Array.from({ length: 120 }, () => cmp(1)),
    }
    mockClipboard(JSON.stringify(big))
    expect(await pasteNode()).toEqual({ ok: false, message: NOT_OURS })
    mockClipboard('x'.repeat(2_000_000))
    expect(await pasteNode()).toEqual({ ok: false, message: NOT_OURS })
  })

  it('prefers a rule copied in this session over unrelated clipboard text, but not over a wrapper', async () => {
    await copyNode(cmp(11))
    mockClipboard('some other text')
    expect(await pasteNode()).toEqual({ ok: true, node: cmp(11) })
    mockClipboard(JSON.stringify({ nse: 'rule', version: 1, node: cmp(12) }))
    expect(await pasteNode()).toEqual({ ok: true, node: cmp(12) })
  })
  it('only a version number above 1 is "newer"; other versions are not our rule', async () => {
    for (const version of [0, -1, 'x', null, 1.5]) {
      mockClipboard(JSON.stringify({ nse: 'rule', version, node: cmp(1) }))
      expect(await pasteNode()).toEqual({ ok: false, message: NOT_OURS })
    }
    mockClipboard(JSON.stringify({ nse: 'rule', version: 3, node: cmp(1) }))
    expect(await pasteNode()).toEqual({
      ok: false,
      message: 'That rule is from a newer version of this app.',
    })
  })
  it('a bare rule on the system clipboard is a newer copy than the one in memory', async () => {
    await copyNode(cmp(1))
    mockClipboard(JSON.stringify(cmp(7)))
    const result = await pasteNode()
    expect(result).toEqual({ ok: true, node: cmp(7) })
  })
})
