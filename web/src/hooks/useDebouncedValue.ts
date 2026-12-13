import { useEffect, useState } from 'react'

/** The value, `ms` after it last changed. The first value is returned at once (no wait on page load). */
export function useDebouncedValue<T>(value: T, ms: number): T {
  const [shown, setShown] = useState(value)
  useEffect(() => {
    if (Object.is(shown, value)) return
    const timer = setTimeout(() => {
      setShown(value)
    }, ms)
    return () => {
      clearTimeout(timer)
    }
  }, [value, ms, shown])
  return shown
}
