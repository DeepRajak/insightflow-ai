'use client'

import { motion } from 'framer-motion'
import type { ChatSuggestion } from './types'

interface Props {
  suggestions: ChatSuggestion[] | string[]
  onPick: (question: string) => void
  /** Compact = inline chips after assistant reply. Default = grid of starter prompts. */
  variant?: 'starter' | 'inline'
}

function normalize(s: ChatSuggestion | string): ChatSuggestion {
  return typeof s === 'string' ? { label: s, question: s } : s
}

export function SuggestedQuestions({ suggestions, onPick, variant = 'inline' }: Props) {
  if (!suggestions.length) return null
  const items = suggestions.map(normalize)

  if (variant === 'starter') {
    return (
      <div className="grid gap-2 sm:grid-cols-2">
        {items.map((s, i) => (
          <motion.button
            key={s.label}
            onClick={() => onPick(s.question)}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.4, delay: i * 0.05 }}
            className="group relative border border-foreground/20 bg-paper-card px-4 py-3 text-left transition-all hover:border-vermillion hover:shadow-[3px_3px_0_#0a0a0a]"
          >
            <span className="eyebrow block">Question {String.fromCharCode(65 + i)}</span>
            <span className="mt-1 block font-serif text-base italic leading-snug group-hover:text-vermillion">
              {s.label}
            </span>
          </motion.button>
        ))}
      </div>
    )
  }

  return (
    <div className="flex flex-wrap items-center gap-2">
      <span className="eyebrow">Follow up →</span>
      {items.map((s) => (
        <button
          key={s.label}
          onClick={() => onPick(s.question)}
          className="group inline-flex items-center border border-foreground/20 bg-paper-card px-3 py-1.5 text-xs italic font-serif transition-colors hover:border-vermillion hover:bg-vermillion hover:text-paper-card"
        >
          {s.label}
        </button>
      ))}
    </div>
  )
}
