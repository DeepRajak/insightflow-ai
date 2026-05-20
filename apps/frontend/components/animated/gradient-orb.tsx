"use client"

import { motion, useScroll, useTransform } from "framer-motion"
import { useRef } from "react"
import { cn } from "@/lib/utils"

interface GradientOrbProps {
  className?: string
  parallax?: number
  color?: string
}

/**
 * Blurred animated gradient blob. Subtle parallax on scroll.
 * Drop into any `relative` parent — it absolutely positions itself.
 */
export function GradientOrb({
  className,
  parallax = 100,
  color = "hsl(252 87% 67%)",
}: GradientOrbProps) {
  const ref = useRef<HTMLDivElement>(null)
  const { scrollYProgress } = useScroll({
    target: ref,
    offset: ["start end", "end start"],
  })
  const y = useTransform(scrollYProgress, [0, 1], [-parallax, parallax])
  return (
    <motion.div
      ref={ref}
      style={{
        y,
        background: `radial-gradient(circle at center, ${color} 0%, transparent 70%)`,
      }}
      className={cn(
        "pointer-events-none absolute h-[400px] w-[400px] rounded-full opacity-30 blur-3xl",
        "animate-orb-pulse",
        className,
      )}
    />
  )
}
