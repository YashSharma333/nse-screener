import { useCallback, useSyncExternalStore } from 'react'

/** The narrow-screen query: Tailwind's `sm` breakpoint is 640 px, so a phone is below it. */
export const PHONE_QUERY = '(max-width: 639px)'

/**
 * Whether a media query matches now, and again whenever it changes. Without `matchMedia`
 * (jsdom without a mock, very old browsers) it is false, so the wide layout is used.
 */
export function useMediaQuery(query: string): boolean {
  // Keyed by the query so React keeps one subscription instead of resubscribing each render.
  const subscribe = useCallback(
    (notify: () => void) => {
      if (typeof window.matchMedia !== 'function') return () => undefined
      const list = window.matchMedia(query)
      if (typeof list.addEventListener === 'function') {
        list.addEventListener('change', notify)
        return () => {
          list.removeEventListener('change', notify)
        }
      }
      // Old Safari only has the deprecated pair.
      // eslint-disable-next-line @typescript-eslint/no-deprecated
      list.addListener(notify)
      return () => {
        // eslint-disable-next-line @typescript-eslint/no-deprecated
        list.removeListener(notify)
      }
    },
    [query],
  )
  return useSyncExternalStore(
    subscribe,
    () => typeof window.matchMedia === 'function' && window.matchMedia(query).matches,
    () => false,
  )
}

export function useIsPhone(): boolean {
  return useMediaQuery(PHONE_QUERY)
}
