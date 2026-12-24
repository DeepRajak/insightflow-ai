"use client"

import { useRef, type CSSProperties, type ReactNode } from "react"
import { useFirstView } from "./use-first-view"

type RevealVariant = "rise" | "wipe" | "press" | "fade"

interface RevealProps {
  children: ReactNode
  /** "rise" slides up, "wipe" uncovers left to right, "press" lands flat like a stamp, "fade" only fades. Default "rise". */
  variant?: RevealVariant
  /** Seconds to wait once in view. Default 0. */
  delay?: number
  /** Seconds the entrance takes. Default 0.6. */
  duration?: number
  /** Travel in px for "rise". Default 24. */
  distance?: number
  className?: string
  style?: CSSProperties
}

const FROM: Record<RevealVariant, (distance: number) => Keyframe> = {
  rise: (d) => ({ opacity: 0, transform: `translateY(${d}px)` }),
  wipe: () => ({ clipPath: "inset(0% 100% 0% 0%)" }),
  press: () => ({ opacity: 0, transform: "scale(1.12) rotate(-2deg)" }),
  fade: () => ({ opacity: 0 }),
}
const TO: Record<RevealVariant, Keyframe> = {
  rise: { opacity: 1, transform: "none" },
  wipe: { clipPath: "inset(0% 0% 0% 0%)" },
  press: { opacity: 1, transform: "none" },
  fade: { opacity: 1 },
}

/**
 * Entrance for content below the fold. Plays once, as the first edge comes into view.
 *
 * Until then the content is complete: a printout, a picture of the whole page and find in page show it.
 * What is in view from the start stays as it is, and so does everything under reduced motion.
 */
export function Reveal({ children, variant = "rise", delay = 0, duration = 0.6, distance = 24, className, style }: RevealProps) {
  const ref = useRef<HTMLDivElement>(null)

  useFirstView(ref, () => {
    ref.current?.animate([FROM[variant](distance), TO[variant]], {
      delay: delay * 1000,
      duration: duration * 1000,
      easing: "cubic-bezier(0.22, 1, 0.36, 1)",
      fill: "backwards",
    })
  })

  return (
    <div ref={ref} data-motion className={className} style={style}>
      {children}
    </div>
  )
}
