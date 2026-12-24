"use client"

import { useLayoutEffect, useRef, type RefObject } from "react"
import { usePrefersReducedMotion } from "./use-prefers-reduced-motion"

/**
 * One scroll listener, one frame loop and one round of measuring for the whole page, however many
 * things follow the scroll. Positions are measured when the page changes size, never while scrolling,
 * and an element is only written to when its own progress moves.
 */

/** A line on the element and the line on the screen it meets. 0 is the top edge, 1 the bottom edge. */
type Meeting = [element: number, screen: number]

interface ScrollRange {
  /** Progress is 0 here. Default: the element's top reaches the bottom of the screen. */
  start?: Meeting
  /** Progress is 1 here. Default: the element's bottom leaves the top of the screen. */
  end?: Meeting
  /** Follow a little behind, so a mouse wheel's jumps are not seen as jumps. Default true. */
  smooth?: boolean
}

interface Follower extends Required<ScrollRange> {
  el: HTMLElement
  apply: (progress: number) => void
  from: number
  to: number
  /** Null until the first frame, which goes straight to where the page is. */
  now: number | null
}

const followers = new Set<Follower>()
let frame = 0
let last = 0
let stale = true
let sizes: ResizeObserver | undefined

/**
 * Distance from the top of the page, without any transforms, so a moving element never chases itself. A pinned
 * element is measured where it would be if it were not pinned: a reload can start in the middle of a pinned stretch.
 */
function pageTop(el: HTMLElement) {
  let y = 0
  for (let n: Element | null = el; n instanceof HTMLElement; n = n.offsetParent) {
    const pinned = getComputedStyle(n).position === "sticky"
    if (pinned) n.style.position = "static"
    y += n.offsetTop
    if (pinned) n.style.position = ""
  }
  return y
}

function measure(f: Follower) {
  const top = pageTop(f.el)
  const height = f.el.offsetHeight
  f.from = top + f.start[0] * height - f.start[1] * window.innerHeight
  f.to = top + f.end[0] * height - f.end[1] * window.innerHeight
}

const progressAt = (f: Follower, y: number) =>
  f.to <= f.from ? (y >= f.from ? 1 : 0) : Math.min(1, Math.max(0, (y - f.from) / (f.to - f.from)))

function tick(time: number) {
  frame = 0
  const dt = last ? Math.min((time - last) / 1000, 0.05) : 1 / 60
  last = time
  if (stale) {
    stale = false
    followers.forEach(measure)
  }
  const y = window.scrollY
  let moving = false
  for (const f of followers) {
    const target = progressAt(f, y)
    if (target === f.now) continue
    const gap = target - (f.now ?? target)
    f.now = !f.smooth || Math.abs(gap) < 0.0008 ? target : target - gap * Math.exp(-dt * 16)
    if (f.now !== target) moving = true
    f.apply(f.now)
  }
  if (moving) wake()
  else last = 0
}

function wake() {
  frame ||= requestAnimationFrame(tick)
}
function resized() {
  stale = true
  wake()
}

function follow(f: Follower) {
  if (followers.size === 0) {
    window.addEventListener("scroll", wake, { passive: true })
    window.addEventListener("resize", resized)
    // Content that loads or opens further up moves everything below it.
    sizes = new ResizeObserver(resized)
    sizes.observe(document.body)
  }
  followers.add(f)
  // Measured together in the next frame, which still comes before the next paint.
  resized()
  return () => {
    followers.delete(f)
    if (followers.size) return
    window.removeEventListener("scroll", wake)
    window.removeEventListener("resize", resized)
    sizes?.disconnect()
    cancelAnimationFrame(frame)
    frame = last = 0
  }
}

/**
 * Calls `apply` with the element's scroll progress, 0 to 1. Write to a transform or an opacity in it, or to
 * a CSS variable on a small element. Under reduced motion it is never called, so the finished state has to
 * be what the markup shows by itself. That also covers printing and pages without JavaScript.
 */
export function useScrollProgress(
  ref: RefObject<HTMLElement | null>,
  apply: (progress: number) => void,
  { start: [startEl, startScreen] = [0, 1], end: [endEl, endScreen] = [1, 0], smooth = true }: ScrollRange = {},
) {
  const reduced = usePrefersReducedMotion()
  const latest = useRef(apply)
  useLayoutEffect(() => {
    latest.current = apply
  })
  useLayoutEffect(() => {
    const el = ref.current
    if (!el || reduced) return
    return follow({
      el, smooth, start: [startEl, startScreen], end: [endEl, endScreen], from: 0, to: 0, now: null,
      apply: (p) => latest.current(p),
    })
  }, [ref, reduced, smooth, startEl, startScreen, endEl, endScreen])
}
