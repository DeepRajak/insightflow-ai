'use client'

/**
 * Thinking indicator — three editorial dots that pulse while the LLM works.
 * Uses the same square aesthetic as everything else, not generic spinners.
 */
import { motion } from 'framer-motion'

export function ThinkingIndicator() {
  return (
    <motion.div
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      className="flex items-center gap-3 border-l-2 border-vermillion bg-paper-soft px-4 py-3"
    >
      <span className="eyebrow">Composing</span>
      <div className="flex items-center gap-1">
        {[0, 1, 2].map((i) => (
          <motion.span
            key={i}
            className="block h-1.5 w-1.5 bg-vermillion"
            animate={{ opacity: [0.3, 1, 0.3] }}
            transition={{ duration: 1.2, repeat: Infinity, delay: i * 0.2 }}
          />
        ))}
      </div>
      <span className="font-serif text-sm italic text-muted-foreground">
        querying the dataset…
      </span>
    </motion.div>
  )
}
