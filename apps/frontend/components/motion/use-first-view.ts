"use client"

import { useEffect, useLayoutEffect, useRef, type RefObject } from "react"
import { usePrefersReducedMotion } from "./use-prefers-reduced-motion"

/**
 * Calls `play` the first time the element comes into view, to animate something that is already complete.
 * Nothing is hidden while it waits, so a printout, a picture of the whole page and find in page all show it.
 * What is in view from the start stays as it is. Under reduced motion `play` is never called.
 */
export function useFirstView(ref: RefObject<Element | null>, play: () => void) {
  const reduced = usePrefersReducedMotion()
  const latest = useRef(play)
  useLayoutEffect(() => {
    latest.current = play
  })
  useEffect(() => {
    const el = ref.current
    if (!el || reduced) return
    let first = true
    const io = new IntersectionObserver(([entry]) => {
      const fromTheStart = first
      first = false
      if (!entry.isIntersecting) return
      io.disconnect()
      if (!fromTheStart) latest.current()
    })
    io.observe(el)
    return () => io.disconnect()
  }, [ref, reduced])
}
