'use client'

import { useMutation, useQueryClient } from '@tanstack/react-query'
import { TriangleAlert } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import { action } from '@/components/shared/action'
import { FIELD } from '@/components/shared/field'
import { problemText, refreshDefinitions } from '@/hooks/use-datasets'
import { api, type DatasetDetail, type MetricItem } from '@/lib/api'
import { cn } from '@/lib/utils'
import { plainName } from './facts'

/** A column the SQL names that the data no longer has. Text in single quotes is a value, not a column. */
function missingColumn(expression: string, columns: Set<string>): string | null {
  if (!columns.size) return null
  const named: string[] = expression.replace(/'(?:[^']|'')*'/g, '').match(/"(?:[^"]|"")+"/g) ?? []
  return named.map((n) => n.slice(1, -1).replace(/""/g, '"')).find((n) => !columns.has(n.toLowerCase())) ?? null
}

/** Definitions that name a column the data no longer has, by id. */
export function brokenOf(data: DatasetDetail): Map<string, string> {
  const columns = (data.schema_info?.columns ?? []) as Array<{ name: string }>
  // The table itself is called "data", and some definitions say so.
  const known = new Set(columns.length ? ['data', ...columns.map((c) => c.name.toLowerCase())] : [])
  return new Map(data.metrics.flatMap((m) => {
    const gone = missingColumn(m.expression, known)
    return gone ? [[m.id, gone] as const] : []
  }))
}

/** What the AI is given with every question. Editors can correct one in place. */
export function Definitions({ datasetId, metrics, broken, canEdit }: {
  datasetId: string; metrics: MetricItem[]; broken: Map<string, string>; canEdit: boolean
}) {
  return (
    <ul className="border-t border-ink/20">
      {metrics.map((m) => (
        <Definition key={m.id} datasetId={datasetId} metric={m} gone={broken.get(m.id) ?? null} canEdit={canEdit} />
      ))}
    </ul>
  )
}

function Definition({ datasetId, metric: m, gone, canEdit }: {
  datasetId: string; metric: MetricItem; gone: string | null; canEdit: boolean
}) {
  /** Null until it is first opened. Once it is closed again, the button that opens it takes the focus back. */
  const [editing, setEditing] = useState<boolean | null>(null)
  const [shown, setShown] = useState(false)
  const qc = useQueryClient()
  const save = useMutation({
    mutationFn: (expression: string) => api.metrics.update(m.id, { expression }),
    onSuccess: () => {
      setEditing(false)
      refreshDefinitions(qc, datasetId)
      toast.success(`Saved. Answers now use the new definition of ${plainName(m.name)}.`)
    },
  })
  return (
    <li className="grid gap-x-8 gap-y-1 border-b border-ink/20 py-3 last:border-0 md:grid-cols-[14rem_minmax(0,1fr)]">
      <p className="break-words font-medium">{plainName(m.name)}</p>
      <div className="min-w-0">
        {gone && (
          <p className="mb-1 flex gap-2 text-vermillion-ink">
            <TriangleAlert className="mt-1 h-4 w-4 shrink-0" aria-hidden />
            <span>Broken: the column {gone} is gone, so this cannot be worked out.</span>
          </p>
        )}
        {m.description && <p className="leading-relaxed text-ink-mute">{m.description}</p>}
        {editing ? (
          <form
            className="mt-2 max-w-2xl"
            onSubmit={(e) => {
              e.preventDefault()
              save.mutate(String(new FormData(e.currentTarget).get('expression')).trim())
            }}
          >
            <label className="text-sm font-medium">
              SQL for {plainName(m.name)}
              <textarea
                name="expression" defaultValue={m.expression} required maxLength={2000} rows={3} autoFocus spellCheck={false}
                className={cn(FIELD, 'font-mono font-normal sm:text-xs')}
              />
            </label>
            {save.isError && <p role="alert" className="mt-1 text-sm text-vermillion-ink">{problemText(save.error, 'Could not save.')}</p>}
            <div className="mt-2 flex items-center gap-5">
              <button type="submit" disabled={save.isPending} className={action('small', 'min-h-10')}>{save.isPending ? 'Testing…' : 'Test and save'}</button>
              <button
                type="button"
                onClick={() => {
                  setEditing(false)
                  save.reset()
                }}
                className={action('quiet', 'min-h-10')}
              >
                Cancel
              </button>
            </div>
          </form>
        ) : (
          <>
            <div className="flex flex-wrap items-center gap-x-6">
              <button type="button" aria-expanded={shown} onClick={() => setShown(!shown)} className={action('quiet')}>
                {shown ? 'Hide the SQL' : 'See the SQL'}<span className="sr-only"> for {plainName(m.name)}</span>
              </button>
              {canEdit && (
                <button type="button" autoFocus={editing === false} onClick={() => setEditing(true)} className={action('quiet')}>
                  Change it<span className="sr-only">: {plainName(m.name)}</span>
                </button>
              )}
            </div>
            {shown && <code className="mt-1 block break-words border-l-2 border-ink/20 pl-3 font-mono text-xs leading-relaxed">{m.expression}</code>}
          </>
        )}
      </div>
    </li>
  )
}
