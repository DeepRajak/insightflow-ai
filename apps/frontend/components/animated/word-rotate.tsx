"use client"

import { AnimatePresence, motion, type MotionProps } from "framer-motion"
import { useEffect, useState } from "react"
import { cn } from "@/lib/utils"

interface WordRotateProps {
  words: string[]
  duration?: number
  className?: string
  motionProps?: MotionProps
}

export function WordRotate({
  words,
  duration = 2500,
  className,
  motionProps = {
    initial: { opacity: 0, y: -40 },
    animate: { opacity: 1, y: 0 },
    exit: { opacity: 0, y: 40 },
    transition: { duration: 0.4, ease: "easeOut" },
  },
}: WordRotateProps) {
  const [index, setIndex] = useState(0)
  useEffect(() => {
    const t = setInterval(() => setIndex((i) => (i + 1) % words.length), duration)
    return () => clearInterval(t)
  }, [words.length, duration])

  return (
    <span className={cn("inline-block overflow-hidden align-bottom", className)}>
      <AnimatePresence mode="wait">
        <motion.span key={words[index]} className="inline-block" {...motionProps}>
          {words[index]}
        </motion.span>
      </AnimatePresence>
    </span>
  )
}
