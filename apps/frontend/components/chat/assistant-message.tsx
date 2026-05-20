'use client'

import { useState } from 'react'
import { motion } from 'framer-motion'
import { ChevronDown, ChevronUp, Code, Database, Pin, Zap } from 'lucide-react'
import { toast } from 'sonner'

import { ChartRenderer, DataTable } from '@/components/charts'
import { usePinQuery } from '@/hooks/use-queries'
import type { AIQueryResponse } from '@/lib/api'
import { ApiError } from '@/lib/api'
import { ConfidenceBadge } from './confidence-badge'
import { SuggestedQuestions } from './suggested-questions'

interface Props {
  payload: AIQueryResponse
  onFollowup: (q: string) => void
  ts: number
}

export function AssistantMessage({ payload, onFollowup, ts }: Props) {
  const [sqlOpen, setSqlOpen] = useState(false)
  const [tableOpen, setTableOpen] = useState(false)
  const pin = usePinQuery()

  const {
    sql,
    chart_type,
    chart_config,
    result_data,
    insight,
    followups,
    confidence,
    cache_hit,
    provider,
    execution_ms,
    query_id,
  } = payload

  function handlePin() {
    pin.mutate(query_id, {
      onSuccess: () => toast.success('Pinned — find it in dashboards'),
      onError: (e) => toast.error(e instanceof ApiError ? e.message : 'Could not pin'),
    })
  }

  return (
    <motion.article
      initial={{ opacity: 0, y: 8 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4 }}
      className="space-y-4 border-l-2 border-vermillion bg-paper-card p-5 shadow-[3px_3px_0_rgba(10,10,10,0.06)]"
    >
      <header className="flex flex-wrap items-center gap-2">
        <span className="eyebrow">
          InsightFlow ·{' '}
          {new Date(ts).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
        </span>
        {provider && (
          <span className="inline-flex items-center gap-1 border border-foreground/20 px-2 py-0.5 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
            <Database className="h-3 w-3" /> {provider}
          </span>
        )}
        {cache_hit && (
          <span className="inline-flex items-center gap-1 border border-forest/40 bg-forest/5 px-2 py-0.5 font-mono text-[10px] uppercase tracking-[0.18em] text-forest">
            <Zap className="h-3 w-3" /> cache hit
          </span>
        )}
        {execution_ms != null && (
          <span className="font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
            · {execution_ms}ms
          </span>
        )}
        <ConfidenceBadge confidence={confidence} />
      </header>

      {/* Insight — the editorial lede */}
      {insight && (
        <p className="font-serif text-lg leading-snug" style={{ fontVariationSettings: '"opsz" 80' }}>
          {insight}
        </p>
      )}

      {/* Chart */}
      {result_data.rows.length > 0 && (
        <div className="border border-foreground/15 bg-paper p-4">
          <ChartRenderer
            chartType={chart_type}
            chartConfig={chart_config as Record<string, unknown>}
            result={result_data}
            height={280}
            bare
          />
        </div>
      )}

      {/* Follow-up chips */}
      {followups?.length > 0 && (
        <SuggestedQuestions suggestions={followups} onPick={onFollowup} variant="inline" />
      )}

      {/* Toolbar — SQL toggle, table toggle, pin */}
      <footer className="flex flex-wrap items-center gap-2 border-t border-foreground/10 pt-3">
        <button
          type="button"
          onClick={() => setSqlOpen((v) => !v)}
          className="inline-flex items-center gap-1.5 border border-foreground/20 px-2 py-1 font-mono text-[10px] uppercase tracking-[0.18em] hover:bg-foreground hover:text-background"
        >
          <Code className="h-3 w-3" />
          SQL
          {sqlOpen ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
        </button>
        <button
          type="button"
          onClick={() => setTableOpen((v) => !v)}
          className="inline-flex items-center gap-1.5 border border-foreground/20 px-2 py-1 font-mono text-[10px] uppercase tracking-[0.18em] hover:bg-foreground hover:text-background"
        >
          Table · {result_data.rows.length} rows
          {tableOpen ? <ChevronUp className="h-3 w-3" /> : <ChevronDown className="h-3 w-3" />}
        </button>
        <button
          type="button"
          onClick={handlePin}
          disabled={pin.isPending}
          className="ml-auto inline-flex items-center gap-1.5 border border-vermillion px-2 py-1 font-mono text-[10px] uppercase tracking-[0.18em] text-vermillion hover:bg-vermillion hover:text-paper-card disabled:opacity-40"
        >
          <Pin className="h-3 w-3" />
          {pin.isPending ? 'Pinning…' : 'Pin to dashboard'}
        </button>
      </footer>

      {sqlOpen && (
        <motion.pre
          initial={{ opacity: 0, height: 0 }}
          animate={{ opacity: 1, height: 'auto' }}
          className="overflow-x-auto border border-foreground/20 bg-secondary p-3 font-mono text-xs"
        >
          {sql}
        </motion.pre>
      )}

      {tableOpen && (
        <motion.div initial={{ opacity: 0, height: 0 }} animate={{ opacity: 1, height: 'auto' }}>
          <DataTable rows={result_data.rows} columns={result_data.columns} maxHeight={320} pageSize={15} />
        </motion.div>
      )}
    </motion.article>
  )
}
