import { useEffect, useRef, useState } from 'react'

/**
 * True once the element has been on screen. Without IntersectionObserver (old browsers, jsdom)
 * it is true at once, so content loads rather than waits for an observer that never comes.
 */
export function useInView<T extends Element>() {
  const ref = useRef<T>(null)
  const [seen, setSeen] = useState(() => typeof IntersectionObserver === 'undefined')
  useEffect(() => {
    const el = ref.current
    if (seen || el === null) return
    const observer = new IntersectionObserver((entries) => {
      if (entries.some((e) => e.isIntersecting)) {
        setSeen(true)
        observer.disconnect()
      }
    })
    observer.observe(el)
    return () => {
      observer.disconnect()
    }
  }, [seen])
  return { ref, inView: seen }
}
