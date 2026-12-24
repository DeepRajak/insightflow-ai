"use client"

import type Lenis from "lenis"
import { useEffect } from "react"

/**
 * Smooth wheel scrolling plus in-page links. Mount once per page. The scroller itself loads after the page.
 * Under reduced motion it does nothing and the browser handles scrolling and anchors.
 */
export function SmoothScroll() {
  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)")
    let turn = 0
    let stop: (() => void) | undefined

    const sync = async () => {
      const mine = ++turn
      stop?.()
      stop = undefined
      if (mq.matches) return
      const { default: Scroller } = await import("lenis").catch(() => ({ default: null }))
      if (Scroller && mine === turn) stop = start(Scroller)
    }
    sync()
    mq.addEventListener("change", sync)
    return () => {
      mq.removeEventListener("change", sync)
      turn += 1
      stop?.()
    }
  }, [])

  return null
}

function start(Scroller: typeof Lenis) {
  const lenis = new Scroller({
    duration: 1,
    easing: (t: number) => Math.min(1, 1.001 - Math.pow(2, -10 * t)),
    smoothWheel: true,
  })

  // Frames run only while a scroll is under way. A page at rest costs nothing.
  let frame = 0
  const tick = (time: number) => {
    lenis.raf(time)
    frame = lenis.isScrolling === "smooth" ? requestAnimationFrame(tick) : 0
  }
  const wake = () => {
    if (frame) return
    // Sets the clock, so the first frame does not count the time spent resting.
    lenis.raf(performance.now())
    frame = requestAnimationFrame(tick)
  }
  lenis.on("virtual-scroll", wake)

  const onClick = (e: MouseEvent) => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
    const link = (e.target as Element | null)?.closest?.("a[href^='#']")
    const id = link?.getAttribute("href")?.slice(1)
    const target = id ? document.getElementById(id) : null
    if (!target) return
    e.preventDefault()
    history.pushState(null, "", `#${id}`)
    wake()
    lenis.scrollTo(target, { duration: 1.4 })
    // Move keyboard focus with the view, as a native anchor would.
    if (!target.hasAttribute("tabindex")) target.setAttribute("tabindex", "-1")
    target.focus({ preventScroll: true })
  }
  document.addEventListener("click", onClick)

  return () => {
    cancelAnimationFrame(frame)
    document.removeEventListener("click", onClick)
    lenis.destroy()
  }
}
