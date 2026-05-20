'use client'

import { motion } from 'framer-motion'
import { SuggestedQuestions } from './suggested-questions'
import type { DatasetDetail } from '@/lib/api'

interface Props {
  dataset: DatasetDetail
  onPick: (q: string) => void
}

/**
 * Empty-chat state — uses dataset metrics/KPIs to suggest contextual starter prompts
 * instead of generic "show top 5 by X" defaults.
 */
function buildSuggestions(dataset: DatasetDetail): string[] {
  const measure = dataset.metrics?.find((m) => m.kind === 'measure')?.name
  const dim = dataset.metrics?.find((m) => m.kind === 'dimension')?.name
  const cols = (dataset.schema_info?.columns as Array<{ name: string; type?: string }> | undefined) ?? []
  const numeric = cols.find((c) => c.type === 'numeric')?.name
  const date = cols.find((c) => c.type === 'datetime' || c.type === 'time')?.name
  const cat = cols.find((c) => c.type === 'categorical')?.name

  const suggestions = new Set<string>()

  if (measure && dim) suggestions.add(`Show top 5 ${dim} by ${measure}`)
  if (measure && date) suggestions.add(`How has ${measure} changed over time?`)
  if (dim && measure) suggestions.add(`Compare ${measure} across ${dim}`)
  if (numeric) suggestions.add(`What's the distribution of ${numeric}?`)
  if (cat) suggestions.add(`Which ${cat} values appear most often?`)

  // Fallbacks
  if (suggestions.size < 4) {
    suggestions.add('What does this dataset show?')
    suggestions.add('Find any anomalies in the data')
    suggestions.add('Show me the most interesting pattern')
    suggestions.add('Summarize this dataset')
  }

  return Array.from(suggestions).slice(0, 4)
}

export function EmptyChat({ dataset, onPick }: Props) {
  const suggestions = buildSuggestions(dataset)

  return (
    <motion.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      transition={{ duration: 0.6 }}
      className="space-y-8 py-12"
    >
      <div className="text-center">
        <span className="eyebrow">Volume I · Question 01</span>
        <h2
          className="mx-auto mt-3 max-w-2xl font-serif text-3xl font-light leading-[1.05] tracking-tightest sm:text-4xl"
          style={{ fontVariationSettings: '"opsz" 144' }}
        >
          What would you ask your{' '}
          <span className="italic text-vermillion">{dataset.name}</span>?
        </h2>
        <p className="mx-auto mt-3 max-w-md font-serif text-base italic leading-relaxed text-muted-foreground">
          Type a question in plain English. We&apos;ll write the SQL, run it, and explain the result —
          with the query trail to prove it.
        </p>
      </div>

      <div className="mx-auto max-w-2xl">
        <SuggestedQuestions suggestions={suggestions} onPick={onPick} variant="starter" />
      </div>
    </motion.div>
  )
}
