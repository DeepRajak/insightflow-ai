"use client"

import { useEffect, useState, type RefObject } from "react"
import { usePrefersReducedMotion } from "@/components/motion"

export interface Surface {
  canvas: HTMLCanvasElement
  context: WebGL2RenderingContext
}
export interface SceneHandle {
  /** Off while the scene is out of sight, which stops all drawing. */
  setActive(on: boolean): void
  dispose(): void
}
/** Builds a scene in `host`. This is where three.js gets imported, so nothing before it may need it. */
export type OpenScene = (host: HTMLElement, surface: Surface, onLost: () => void) => Promise<SceneHandle>

interface Hints extends Navigator {
  deviceMemory?: number
  connection?: { saveData?: boolean; effectiveType?: string }
}

/** Small machines, metered connections and narrow screens keep the drawing. */
function worthIt(minWidth: number) {
  const { deviceMemory = 8, hardwareConcurrency = 8, connection } = navigator as Hints
  if (window.innerWidth < minWidth) return false
  if (connection?.saveData || connection?.effectiveType?.includes("2g")) return false
  return deviceMemory >= 4 && hardwareConcurrency >= 4
}

/** Null without WebGL, and also when the browser would have to draw it on the processor. */
function openSurface(): Surface | null {
  const canvas = document.createElement("canvas")
  const context = canvas.getContext("webgl2", {
    alpha: true, antialias: true, powerPreference: "high-performance", failIfMajorPerformanceCaveat: true,
  })
  return context && { canvas, context }
}

const TOUCHES = ["pointermove", "pointerdown", "touchstart", "wheel", "scroll", "keydown"] as const

/**
 * Turns a drawing into a live scene when that is worth it. Returns true once the scene has drawn its first
 * frame, so the caller can hide the drawing underneath.
 *
 * It loads three.js only when `host` is on screen or close to it, and then waits for a quiet moment, or with
 * `wait: "touch"` for the reader's first scroll, touch, key or pointer move. It pauses out of sight.
 */
export function useScene(
  host: RefObject<HTMLElement | null>,
  open: OpenScene | null,
  { wait = "idle", minWidth = 0 }: { wait?: "idle" | "touch"; minWidth?: number } = {},
): boolean {
  const reduced = usePrefersReducedMotion()
  const [live, setLive] = useState(false)

  useEffect(() => {
    const el = host.current
    if (!el || !open || reduced || !worthIt(minWidth)) return

    let gone = false
    let started = false
    let near = false
    let visible = false
    let touched = wait === "idle" || window.scrollY > 0
    let scene: SceneHandle | undefined

    const update = () => scene?.setActive(visible && !document.hidden)
    const close = () => {
      scene?.dispose()
      scene = undefined
      setLive(false)
    }
    const load = async () => {
      if (started || gone || !near || !touched) return
      started = true
      await quietMoment()
      if (gone) return
      const surface = openSurface()
      if (!surface) return
      try {
        // A graphics driver can drop the scene before it is even open.
        const opened = await open(el, surface, () => {
          gone = true
          close()
        })
        if (gone) return opened.dispose()
        scene = opened
        update()
        setLive(true)
      } catch {
        // A failed download or a shader the driver refuses. The drawing is still there.
        surface.canvas.remove()
      }
    }

    // Half a screen early, so it is there by the time it is looked at.
    const approach = new IntersectionObserver(([e]) => {
      near = e.isIntersecting
      load()
    }, { rootMargin: "50% 0px" })
    const sight = new IntersectionObserver(([e]) => {
      visible = e.isIntersecting
      update()
    })
    const touch = () => {
      touched = true
      TOUCHES.forEach((t) => window.removeEventListener(t, touch))
      load()
    }
    approach.observe(el)
    sight.observe(el)
    if (!touched) TOUCHES.forEach((t) => window.addEventListener(t, touch, { passive: true }))
    document.addEventListener("visibilitychange", update)
    return () => {
      gone = true
      approach.disconnect()
      sight.disconnect()
      TOUCHES.forEach((t) => window.removeEventListener(t, touch))
      document.removeEventListener("visibilitychange", update)
      close()
    }
  }, [host, open, reduced, wait, minWidth])

  return live
}

function quietMoment(): Promise<void> {
  return new Promise((resolve) => {
    if ("requestIdleCallback" in window) window.requestIdleCallback(() => resolve(), { timeout: 1500 })
    else setTimeout(resolve, 200)
  })
}
