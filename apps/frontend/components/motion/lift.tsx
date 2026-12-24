"use client"

import { useRef, type CSSProperties, type ReactNode } from "react"
import { cn } from "@/lib/utils"
import { useScrollProgress } from "./scroll"

interface LiftProps {
  children: ReactNode
  /** Degrees it leans back when it first enters the screen. Default 38. */
  angle?: number
  /** Degrees it is turned on the desk at first. Default 0. */
  turn?: number
  /** Which edge stays on the desk. Default "bottom", so the top is picked up toward the reader. */
  hinge?: "bottom" | "top"
  className?: string
  style?: CSSProperties
}

// Flat a little before the bottom edge arrives, so tall sheets are not read at an angle.
const FLAT = 0.7

/**
 * A sheet lying on a desk, picked up by scrolling. It follows the scroll in both directions and
 * is always flat once it is fully on screen, so whatever is printed on it can be read.
 */
export function Lift({ children, angle = 38, turn = 0, hinge = "bottom", className, style }: LiftProps) {
  const ref = useRef<HTMLDivElement>(null)
  const sheet = useRef<HTMLDivElement>(null)

  useScrollProgress(ref, (p) => {
    const left = Math.max(0, 1 - p / FLAT)
    if (sheet.current) sheet.current.style.transform = left ? `rotateX(${(angle * left).toFixed(2)}deg) rotateZ(${(turn * left).toFixed(2)}deg)` : ""
  }, { start: [0, 1], end: [1, 1] })

  return (
    <div ref={ref} className={cn("relative", className)} style={{ perspective: 1400, ...style }}>
      <div ref={sheet} data-motion className="h-full" style={{ transformOrigin: hinge === "bottom" ? "50% 100%" : "50% 0%" }}>
        {children}
      </div>
    </div>
  )
}
