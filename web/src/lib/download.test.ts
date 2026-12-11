import { downloadText, jsonFileName } from './download'

describe('jsonFileName', () => {
  it('lowercases and keeps only a-z, 0-9 and dashes', () => {
    expect(jsonFileName('RSI Momentum + Trail!')).toBe('rsi-momentum-trail.json')
    expect(jsonFileName('  --Hello__World--  ')).toBe('hello-world.json')
  })
  it('falls back when nothing is left', () => {
    expect(jsonFileName('₹₹₹')).toBe('scan.json')
  })
})

describe('downloadText', () => {
  it('clicks a temporary link and revokes the object URL', () => {
    const create = vi.fn(() => 'blob:x')
    const revoke = vi.fn()
    Object.assign(URL, { createObjectURL: create, revokeObjectURL: revoke })
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined)
    vi.useFakeTimers()
    downloadText('a.json', '{}')
    expect(create).toHaveBeenCalledTimes(1)
    expect(click).toHaveBeenCalledTimes(1)
    expect(revoke).not.toHaveBeenCalled()
    vi.runAllTimers()
    expect(revoke).toHaveBeenCalledWith('blob:x')
    vi.useRealTimers()
    expect(document.querySelector('a[download]')).toBeNull()
    click.mockRestore()
  })
})
