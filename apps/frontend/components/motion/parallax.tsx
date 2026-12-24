"use client"

import { useRef, type CSSProperties, type ReactNode } from "react"
import { useScrollProgress } from "./scroll"

interface ParallaxProps {
  children?: ReactNode
  /**
   * Total travel in px while the element crosses the screen. Positive drifts up faster than
   * the page (closer to the reader), negative lags behind (further away). Default 60.
   */
  offset?: number
  /** Same, sideways. Default 0. */
  offsetX?: number
  /** Total rotation in degrees across the same range. Default 0. */
  rotate?: number
  className?: string
  style?: CSSProperties
}

/** Depth parallax. Layer several with different offsets to build depth. Still under reduced motion. */
export function Parallax({ children, offset = 60, offsetX = 0, rotate = 0, className, style }: ParallaxProps) {
  const ref = useRef<HTMLDivElement>(null)
  const layer = useRef<HTMLDivElement>(null)

  useScrollProgress(ref, (p) => {
    if (!layer.current) return
    const away = 0.5 - p
    layer.current.style.transform =
      `translate3d(${(offsetX * away).toFixed(1)}px, ${(offset * away).toFixed(1)}px, 0)` + (rotate ? ` rotate(${(-rotate * away).toFixed(2)}deg)` : "")
  })

  // The outer box stays put, so what is measured never moves.
  return (
    <div ref={ref} className={className} style={{ position: "relative", ...style }}>
      <div ref={layer} data-motion className="h-full">{children}</div>
    </div>
  )
}
