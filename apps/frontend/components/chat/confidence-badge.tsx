'use client'

import { AlertCircle, CheckCircle2 } from 'lucide-react'
import { cn } from '@/lib/utils'

interface Props {
  confidence: number | null
}

/**
 * Confidence badge — shows the model's self-reported confidence.
 *   ≥ 0.85 → "high"
 *   ≥ 0.7  → "moderate"
 *   < 0.7  → "verify" (vermillion warning)
 */
export function ConfidenceBadge({ confidence }: Props) {
  if (confidence == null) return null
  const level: 'high' | 'moderate' | 'verify' =
    confidence >= 0.85 ? 'high' : confidence >= 0.7 ? 'moderate' : 'verify'

  const pct = Math.round(confidence * 100)
  const colors = {
    high: 'border-forest/40 text-forest bg-forest/5',
    moderate: 'border-foreground/30 text-foreground bg-paper-soft',
    verify: 'border-vermillion text-vermillion bg-vermillion/10',
  }[level]

  const Icon = level === 'verify' ? AlertCircle : CheckCircle2
  const label = level === 'verify' ? 'verify' : level

  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 border px-2 py-0.5 font-mono text-[10px] uppercase tracking-[0.18em]',
        colors,
      )}
      title={`Model confidence: ${pct}%`}
    >
      <Icon className="h-3 w-3" />
      {label} · {pct}%
    </span>
  )
}
