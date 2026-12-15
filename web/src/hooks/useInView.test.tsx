import { act, render, screen } from '@testing-library/react'
import { afterEach, vi } from 'vitest'
import { useInView } from './useInView'

function Probe() {
  const { ref, inView } = useInView<HTMLDivElement>()
  return (
    <div ref={ref} data-testid="box">
      {inView ? 'in view' : 'out of view'}
    </div>
  )
}

afterEach(() => vi.unstubAllGlobals())

describe('useInView', () => {
  it('falls back to "in view" when IntersectionObserver is unavailable (jsdom)', () => {
    vi.stubGlobal('IntersectionObserver', undefined)
    render(<Probe />)
    expect(screen.getByTestId('box')).toHaveTextContent('in view')
  })

  it('waits for the observer, stays in view once seen, and disconnects on unmount', () => {
    let callback: (entries: Array<{ isIntersecting: boolean }>) => void = () => undefined
    const disconnect = vi.fn()
    const observe = vi.fn()
    vi.stubGlobal(
      'IntersectionObserver',
      class {
        constructor(cb: typeof callback) {
          callback = cb
        }
        observe = observe
        disconnect = disconnect
      },
    )
    const { unmount } = render(<Probe />)
    expect(screen.getByTestId('box')).toHaveTextContent('out of view')
    expect(observe).toHaveBeenCalledTimes(1)
    act(() => {
      callback([{ isIntersecting: false }])
    })
    expect(screen.getByTestId('box')).toHaveTextContent('out of view')
    act(() => {
      callback([{ isIntersecting: true }])
    })
    expect(screen.getByTestId('box')).toHaveTextContent('in view')
    expect(disconnect).toHaveBeenCalled() // seen once: no need to keep watching
    unmount()
  })
})
