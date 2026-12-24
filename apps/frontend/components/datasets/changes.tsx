'use client'

import { useMutation, useQueryClient } from '@tanstack/react-query'
import { TriangleAlert } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import { action } from '@/components/shared/action'
import { problemText, refreshDefinitions, useDatasetChanges } from '@/hooks/use-datasets'
import { api, type DataLoad, type MetricItem } from '@/lib/api'
import { cn, relativeTime } from '@/lib/utils'
import { count } from './facts'
import { PartError, Section } from './section'

/** What was different the last time the data was loaded, and the loads before it on request. Nothing until there is a second load. */
export function Changes({ id, metrics, canEdit, reading }: { id: string; metrics: MetricItem[]; canEdit: boolean; reading: boolean }) {
  const [all, setAll] = useState(false)
  const { data, isError, refetch } = useDatasetChanges(id)
  if (!data && !isError) return null
  if (data && data.length < 2 && !data[0]?.compared) return null
  const shown = (all ? data : data?.slice(0, 1)) ?? []
  return (
    <Section id="changes" title="Since the last load" note="Every load is compared with the one before">
      {!data && <PartError what="the earlier loads" onRetry={() => refetch()} />}
      <ol className={cn(shown.length > 0 && 'border-t border-ink/20')}>
        {shown.map((load, n) => (
          <li key={load.loaded_at} className="grid gap-x-8 gap-y-2 border-b border-ink/20 py-4 md:grid-cols-[14rem_1fr]">
            <div>
              <p className="font-medium first-letter:uppercase">{relativeTime(load.loaded_at)}</p>
              <p className="tabular text-sm text-ink-mute">{count(load.rows, 'row')}</p>
            </div>
            <div>
              <Load load={load} />
              {n === 0 && canEdit && !reading && <Renamed id={id} load={load} metrics={metrics} />}
            </div>
          </li>
        ))}
      </ol>
      {data && data.length > 1 && (
        <button type="button" onClick={() => setAll(!all)} aria-expanded={all} className={action('small', 'mt-4')}>
          {all ? 'Show only the last load' : `Show ${count(data.length - 1, 'earlier load')}`}
        </button>
      )}
    </Section>
  )
}

function Load({ load }: { load: DataLoad }) {
  if (!load.compared) return <p className="text-ink-mute">First load. The next one is compared with this.</p>
  if (!load.changes.length) return <p className="text-ink-mute">Nothing to report. It was compared with the load before it.</p>
  return (
    <ul className="space-y-2">
      {load.changes.map((c, i) => (
        <li key={i} className="flex max-w-3xl gap-3 leading-relaxed">
          {c.severity !== 'info' && <TriangleAlert className="mt-1 h-4 w-4 shrink-0 text-vermillion" aria-label="Worth checking" />}
          <span className={c.severity === 'info' ? 'text-ink-mute' : undefined}>{c.text}</span>
        </li>
      ))}
    </ul>
  )
}

/** The same SQL with a column's new name. Values in single quotes and function names stay. */
function withNewName(sql: string, column: string, to: string): string {
  const old = column.toLowerCase()
  return sql.replace(/'(?:[^']|'')*'|"((?:[^"]|"")+)"|[\p{L}_][\p{L}\p{N}_]*(?![\p{L}\p{N}_]|\s*\()/gu, (part: string, quoted?: string) =>
    !part.startsWith("'") && (quoted?.replace(/""/g, '"') ?? part).toLowerCase() === old ? `"${to.replace(/"/g, '""')}"` : part)
}

/** One press to point the definitions at a column's new name. Each is tested before it is saved. */
function Renamed({ id, load, metrics }: { id: string; load: DataLoad; metrics: MetricItem[] }) {
  const qc = useQueryClient()
  const fixes = load.changes.flatMap((c) => {
    const { column, renamed_to: to } = c
    return column && to ? metrics.filter((m) => withNewName(m.expression, column, to) !== m.expression).map((metric) => ({ metric, column, to })) : []
  })
  const fix = useMutation({
    mutationFn: async () => {
      const next = new Map<string, string>()
      for (const { metric, column, to } of fixes) {
        next.set(metric.id, withNewName(next.get(metric.id) ?? metric.expression, column, to))
      }
      for (const [metric, expression] of next) await api.metrics.update(metric, { expression })
    },
    onSuccess: () => toast.success('Definitions updated. Answers use the new name now.'),
    onError: (e) => toast.error(problemText(e, 'Could not update the definitions')),
    onSettled: () => refreshDefinitions(qc, id),
  })
  if (!fixes.length) return null
  const names = [...new Set(fixes.map((f) => f.metric.name))]
  const to = [...new Set(fixes.map((f) => f.to))].join(' and ')
  return (
    <button type="button" onClick={() => fix.mutate()} disabled={fix.isPending} className={action('small', 'mt-4 min-h-10')}>
      {fix.isPending ? 'Updating…' : `Use ${to} in ${names.length === 1 ? names[0] : `${names.length} definitions`}`}
    </button>
  )
}
