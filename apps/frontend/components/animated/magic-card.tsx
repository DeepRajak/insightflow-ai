"use client"

import { motion, useMotionTemplate, useMotionValue } from "framer-motion"
import { useRef } from "react"
import { cn } from "@/lib/utils"

interface MagicCardProps {
  children?: React.ReactNode
  className?: string
  gradientSize?: number
  gradientColor?: string
  gradientOpacity?: number
}

/** Card whose border-gradient follows the cursor. Hover-magic effect. */
export function MagicCard({
  children,
  className,
  gradientSize = 300,
  gradientColor = "hsl(252 87% 67% / 0.20)",
  gradientOpacity = 0.8,
}: MagicCardProps) {
  const ref = useRef<HTMLDivElement>(null)
  const mouseX = useMotionValue(-gradientSize)
  const mouseY = useMotionValue(-gradientSize)

  const onMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!ref.current) return
    const r = ref.current.getBoundingClientRect()
    mouseX.set(e.clientX - r.left)
    mouseY.set(e.clientY - r.top)
  }
  const onLeave = () => {
    mouseX.set(-gradientSize)
    mouseY.set(-gradientSize)
  }

  const background = useMotionTemplate`radial-gradient(${gradientSize}px circle at ${mouseX}px ${mouseY}px, ${gradientColor}, transparent 100%)`

  return (
    <div
      ref={ref}
      onMouseMove={onMove}
      onMouseLeave={onLeave}
      className={cn(
        "group relative overflow-hidden rounded-xl border border-border bg-card transition-colors hover:border-primary/30",
        className,
      )}
    >
      <motion.div
        className="pointer-events-none absolute -inset-px rounded-xl opacity-0 transition-opacity duration-300 group-hover:opacity-100"
        style={{ background, opacity: gradientOpacity }}
      />
      <div className="relative">{children}</div>
    </div>
  )
}
