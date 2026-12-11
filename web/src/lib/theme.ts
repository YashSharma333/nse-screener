import { useSyncExternalStore } from 'react'

export type ThemePreference = 'light' | 'dark' | 'system'
export const THEME_KEY = 'nse.theme'
const ORDER: ThemePreference[] = ['light', 'dark', 'system']

function read(): ThemePreference {
  try {
    const v = localStorage.getItem(THEME_KEY)
    if (v === 'light' || v === 'dark' || v === 'system') return v
  } catch {
    /* storage blocked: fall back to system */
  }
  return 'system'
}

function prefersDark(): boolean {
  return (
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(prefers-color-scheme: dark)').matches
  )
}

export function resolveTheme(pref: ThemePreference): 'light' | 'dark' {
  return pref === 'system' ? (prefersDark() ? 'dark' : 'light') : pref
}

let current = read()
const listeners = new Set<() => void>()

function apply(pref: ThemePreference) {
  document.documentElement.classList.toggle('dark', resolveTheme(pref) === 'dark')
}

export function setTheme(pref: ThemePreference) {
  current = pref
  try {
    localStorage.setItem(THEME_KEY, pref)
  } catch {
    /* ignore */
  }
  apply(pref)
  listeners.forEach((l) => {
    l()
  })
}

export function nextTheme(pref: ThemePreference): ThemePreference {
  return ORDER[(ORDER.indexOf(pref) + 1) % ORDER.length] ?? 'system'
}

function subscribe(cb: () => void) {
  listeners.add(cb)
  return () => listeners.delete(cb)
}

// Follow the OS setting while the preference is "system".
if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', () => {
    if (current === 'system') {
      apply('system')
      listeners.forEach((l) => {
        l()
      })
    }
  })
}

/** Re-read storage (used by tests and on first mount). */
export function syncTheme() {
  current = read()
  apply(current)
}

export function useThemePreference(): [ThemePreference, (p: ThemePreference) => void] {
  const pref = useSyncExternalStore(subscribe, () => current)
  return [pref, setTheme]
}

export function useResolvedTheme(): 'light' | 'dark' {
  useSyncExternalStore(subscribe, () => current)
  return resolveTheme(current)
}
