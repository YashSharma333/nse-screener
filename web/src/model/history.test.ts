import { createHistory } from './history'

describe('history', () => {
  it('starts with the initial state and nothing to undo or redo', () => {
    const h = createHistory('a')
    expect(h.present).toBe('a')
    expect(h.canUndo).toBe(false)
    expect(h.canRedo).toBe(false)
    expect(h.undo()).toBe(h)
    expect(h.redo()).toBe(h)
  })

  it('undoes and redoes in order', () => {
    const h = createHistory('a').push('b').push('c')
    expect(h.present).toBe('c')
    const u1 = h.undo()
    expect(u1.present).toBe('b')
    const u2 = u1.undo()
    expect(u2.present).toBe('a')
    expect(u2.canUndo).toBe(false)
    expect(u2.canRedo).toBe(true)
    expect(u2.redo().present).toBe('b')
    expect(u2.redo().redo().present).toBe('c')
    expect(h.present).toBe('c') // earlier values are never changed
  })

  it('drops the redo branch on a new push', () => {
    const h = createHistory('a').push('b').push('c').undo().undo().push('x')
    expect(h.present).toBe('x')
    expect(h.canRedo).toBe(false)
    expect(h.undo().present).toBe('a')
  })

  it('ignores a push of the same state', () => {
    const h = createHistory('a')
    expect(h.push('a')).toBe(h)
  })

  it('keeps at most `limit` undo steps, dropping the oldest', () => {
    let h = createHistory(0, 3)
    for (let i = 1; i <= 5; i++) h = h.push(i)
    expect(h.present).toBe(5)
    let steps = 0
    while (h.canUndo) {
      h = h.undo()
      steps += 1
    }
    expect(steps).toBe(3)
    expect(h.present).toBe(2)
  })
})

describe('history limit guard', () => {
  it('treats a limit below 1 as 1', () => {
    let h = createHistory(0, 0)
    for (let i = 1; i <= 4; i++) h = h.push(i)
    expect(h.undo().present).toBe(3)
    expect(h.undo().canUndo).toBe(false)
    expect(createHistory(0, -5).push(1).push(2).undo().canUndo).toBe(false)
  })
})
