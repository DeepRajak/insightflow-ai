"use client"

import { useRef, type CSSProperties, type PointerEvent, type ReactNode } from "react"
import { usePrefersReducedMotion } from "./use-prefers-reduced-motion"

interface TiltProps {
  children: ReactNode
  /** Largest tilt in degrees. Default 5. */
  max?: number
  /** Perspective in px. Smaller is more dramatic. Default 900. */
  perspective?: number
  className?: string
  style?: CSSProperties
}

/**
 * Turns a surface toward the pointer. Mouse and pen only: touch and reduced motion stay flat.
 * Children can sit in front of the surface with `style={{ transform: "translateZ(24px)" }}`.
 */
export function Tilt({ children, max = 5, perspective = 900, className, style }: TiltProps) {
  const reduced = usePrefersReducedMotion()
  const surface = useRef<HTMLDivElement>(null)

  function onPointerMove(e: PointerEvent<HTMLDivElement>) {
    if (reduced || e.pointerType === "touch" || !surface.current) return
    const r = e.currentTarget.getBoundingClientRect()
    const x = (e.clientX - r.left) / r.width - 0.5
    const y = (e.clientY - r.top) / r.height - 0.5
    surface.current.style.transform = `rotateX(${(-y * 2 * max).toFixed(2)}deg) rotateY(${(x * 2 * max).toFixed(2)}deg)`
  }
  function onPointerLeave() {
    if (surface.current) surface.current.style.transform = ""
  }

  return (
    <div onPointerMove={onPointerMove} onPointerLeave={onPointerLeave} className={className} style={{ perspective, ...style }}>
      <div
        ref={surface}
        data-motion
        className="h-full transition-transform duration-300 ease-out motion-reduce:transition-none"
        style={{ transformStyle: "preserve-3d" }}
      >
        {children}
      </div>
    </div>
  )
}
