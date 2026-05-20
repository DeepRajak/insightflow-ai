'use client'

import { motion } from 'framer-motion'
import { AlertOctagon, AlertTriangle, Info, Moon, X } from 'lucide-react'
import { toast } from 'sonner'

import type { Insight } from '@/lib/api'
import { ApiError } from '@/lib/api'
import { useDismissInsight, useSnoozeInsight } from '@/hooks/use-insights'
import { relativeTime } from '@/lib/utils'

const SEVERITY = {
  info: { Icon: Info, accent: 'border-foreground/30 text-foreground', label: 'Note' },
  warning: { Icon: AlertTriangle, accent: 'border-vermillion text-vermillion', label: 'Warning' },
  critical: { Icon: AlertOctagon, accent: 'border-destructive text-destructive', label: 'Critical' },
} as const

interface Props {
  insight: Insight
}

export function InsightCard({ insight }: Props) {
  const dismiss = useDismissInsight()
  const snooze = useSnoozeInsight()
  const sev = SEVERITY[insight.severity] ?? SEVERITY.info
  const { Icon } = sev

  function onDismiss() {
    dismiss.mutate(insight.id, {
      onSuccess: () => toast.success('Dismissed'),
      onError: (e) => toast.error(e instanceof ApiError ? e.message : 'Could not dismiss'),
    })
  }

  function onSnooze() {
    snooze.mutate(
      { id: insight.id, days: 7 },
      {
        onSuccess: () => toast.success('Snoozed for 7 days'),
        onError: (e) => toast.error(e instanceof ApiError ? e.message : 'Could not snooze'),
      },
    )
  }

  return (
    <motion.article
      initial={{ opacity: 0, y: 4 }}
      animate={{ opacity: 1, y: 0 }}
      className={`relative border-l-2 bg-paper-card p-4 ${sev.accent}`}
    >
      <header className="flex items-start gap-2">
        <Icon className="h-4 w-4 shrink-0" />
        <div className="flex-1">
          <div className="flex items-center justify-between gap-2">
            <span className="font-mono text-[10px] uppercase tracking-[0.18em]">
              {sev.label} · {insight.kind}
            </span>
            <span className="font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
              {relativeTime(insight.created_at)}
            </span>
          </div>
        </div>
      </header>

      <p className="mt-2 font-serif text-base leading-snug text-foreground">
        {insight.narrative}
      </p>

      {insight.suggested_action && (
        <p className="mt-2 border-l border-foreground/20 pl-3 font-serif text-xs italic text-muted-foreground">
          {insight.suggested_action}
        </p>
      )}

      {/* Evidence summary */}
      {insight.evidence_data && (
        <details className="mt-2">
          <summary className="cursor-pointer font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground hover:text-foreground">
            Evidence
          </summary>
          <pre className="mt-2 overflow-x-auto border border-foreground/15 bg-paper p-2 font-mono text-[10px] text-muted-foreground">
            {JSON.stringify(insight.evidence_data, null, 2)}
          </pre>
        </details>
      )}

      <footer className="mt-3 flex items-center justify-end gap-2 border-t border-foreground/10 pt-2">
        <button
          onClick={onSnooze}
          disabled={snooze.isPending}
          className="inline-flex items-center gap-1 border border-foreground/20 px-2 py-1 font-mono text-[10px] uppercase tracking-[0.18em] hover:border-foreground hover:bg-paper-soft disabled:opacity-40"
        >
          <Moon className="h-3 w-3" />
          Snooze 7d
        </button>
        <button
          onClick={onDismiss}
          disabled={dismiss.isPending}
          className="inline-flex items-center gap-1 border border-foreground/20 px-2 py-1 font-mono text-[10px] uppercase tracking-[0.18em] hover:border-vermillion hover:bg-vermillion hover:text-paper-card disabled:opacity-40"
        >
          <X className="h-3 w-3" />
          Dismiss
        </button>
      </footer>
    </motion.article>
  )
}
