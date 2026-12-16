import { useSyncExternalStore } from 'react'

/** The narrow-screen query: Tailwind's `sm` breakpoint is 640 px, so a phone is below it. */
export const PHONE_QUERY = '(max-width: 639px)'

/**
 * Whether a media query matches now, and again whenever it changes. Without `matchMedia`
 * (jsdom without a mock, very old browsers) it is false, so the wide layout is used.
 */
export function useMediaQuery(query: string): boolean {
  return useSyncExternalStore(
    (notify) => {
      if (typeof window.matchMedia !== 'function') return () => undefined
      const list = window.matchMedia(query)
      list.addEventListener('change', notify)
      return () => {
        list.removeEventListener('change', notify)
      }
    },
    () => typeof window.matchMedia === 'function' && window.matchMedia(query).matches,
    () => false,
  )
}

export function useIsPhone(): boolean {
  return useMediaQuery(PHONE_QUERY)
}
