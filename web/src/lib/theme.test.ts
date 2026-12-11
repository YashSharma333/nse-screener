import { afterEach, beforeEach, vi } from 'vitest'
import { syncTheme } from './theme'

function stubSystemDark(dark: boolean) {
  vi.stubGlobal(
    'matchMedia',
    vi.fn(() => ({ matches: dark, addEventListener: vi.fn(), removeEventListener: vi.fn() })),
  )
}

beforeEach(() => {
  document.documentElement.classList.remove('dark')
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  localStorage.clear()
})

describe('theme fallbacks', () => {
  it('uses the system preference when storage throws', () => {
    stubSystemDark(true)
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked')
    })
    syncTheme()
    expect(document.documentElement).toHaveClass('dark')
  })
  it('uses the system preference when the stored value is corrupt', () => {
    stubSystemDark(true)
    localStorage.setItem('nse.theme', 'x')
    syncTheme()
    expect(document.documentElement).toHaveClass('dark')
    stubSystemDark(false)
    syncTheme()
    expect(document.documentElement).not.toHaveClass('dark')
  })
  it('applies a stored light choice even on a dark system', () => {
    stubSystemDark(true)
    localStorage.setItem('nse.theme', 'light')
    syncTheme()
    expect(document.documentElement).not.toHaveClass('dark')
  })
})
