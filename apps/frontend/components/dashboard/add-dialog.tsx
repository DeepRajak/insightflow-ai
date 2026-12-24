'use client'

import { Check } from 'lucide-react'
import Link from 'next/link'
import { useState } from 'react'

import { NeedsData } from '@/components/brief/needs-data'
import { action } from '@/components/shared/action'
import { FIELD, PANEL } from '@/components/shared/field'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { useDataset, useDatasets } from '@/hooks/use-datasets'
import { useQueryHistory } from '@/hooks/use-queries'
import type { PulseMetric } from '@/lib/api'
import { cn, formatChange, formatMeasure, relativeTime } from '@/lib/utils'
import { answerTitle, recentAnswers } from './starter'
import { genId, type FigureWidget, type Widget } from './types'

export type AddKind = 'figure' | 'chart'

type FigureConfig = FigureWidget['config']

interface Props {
  /** What to choose from. Null while closed. */
  kind: AddKind | null
  onKind: (kind: AddKind) => void
  onClose: () => void
  /** What is on the board already. */
  widgets: Widget[]
  onAdd: (widget: Widget) => void
  /** Set when an existing figure is being pointed at a measure: choosing one ends the dialog. */
  onReplace?: (config: FigureConfig) => void
}

export function AddDialog({ kind, onKind, onClose, widgets, onAdd, onReplace }: Props) {
  return (
    <Dialog open={kind !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className={cn(PANEL, 'max-w-2xl')}>
        <DialogHeader>
          <DialogTitle className="heading-display pr-8 text-3xl">
            {onReplace ? 'Choose a measure' : 'Add to this dashboard'}
          </DialogTitle>
          <DialogDescription className="text-base text-ink-mute">
            {kind === 'chart'
              ? 'A chart is a recent answer to a question. It is worked out again whenever the data is loaded.'
              : 'A figure follows one measure, so it always shows the latest full period.'}
          </DialogDescription>
        </DialogHeader>
        {!onReplace && (
          <div className="flex gap-2" role="group" aria-label="What to add">
            {(['figure', 'chart'] as const).map((k) => (
              <button
                key={k}
                type="button"
                aria-pressed={kind === k}
                onClick={() => onKind(k)}
                className={action('small', cn('min-h-10 flex-1', kind === k && 'border-ink bg-ink text-paper-card'))}
              >
                {k === 'figure' ? 'Figures' : 'Charts'}
              </button>
            ))}
          </div>
        )}
        {kind && <Choose kind={kind} widgets={widgets} onAdd={onAdd} onReplace={onReplace} />}
        {!onReplace && (
          <button type="button" onClick={onClose} className={action('secondary', 'w-full')}>Done</button>
        )}
      </DialogContent>
    </Dialog>
  )
}

const Rows = () => (
  <div className="space-y-3" role="status" aria-label="Loading">
    {[0, 1, 2].map((i) => <div key={i} className="h-16 animate-pulse bg-ink/5" />)}
  </div>
)

function Failed({ onRetry }: { onRetry: () => void }) {
  return (
    <div role="alert" className="border-l-2 border-ink pl-4">
      <p>This did not load. The server may still be waking up.</p>
      <button type="button" onClick={onRetry} className={action('small', 'mt-3')}>Try again</button>
    </div>
  )
}

function Choose({ kind, ...rest }: Pick<Props, 'widgets' | 'onAdd' | 'onReplace'> & { kind: AddKind }) {
  const { data, isError, refetch } = useDatasets()
  const [picked, setPicked] = useState('')
  if (!data) return isError ? <Failed onRetry={() => refetch()} /> : <Rows />
  const ready = data.filter((d) => d.eda_status === 'done')
  if (!ready.length) return <NeedsData />
  const dataset = ready.find((d) => d.id === picked) ?? ready[0]
  return (
    <div className="min-w-0 space-y-4">
      <label className="block text-sm font-medium">
        From
        <select className={FIELD} value={dataset.id} onChange={(e) => setPicked(e.target.value)}>
          {ready.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </select>
      </label>
      {kind === 'figure' ? <Measures key={dataset.id} datasetId={dataset.id} {...rest} /> : <Answers key={dataset.id} datasetId={dataset.id} {...rest} />}
    </div>
  )
}

function AddButton({ added, label, onClick, children }: { added: boolean; label: string; onClick: () => void; children: string }) {
  return (
    <button
      type="button"
      // Not `disabled`, which would drop the keyboard focus of whoever just pressed it.
      aria-disabled={added}
      onClick={() => !added && onClick()}
      aria-label={added ? `${label}, on the dashboard` : label}
      className={action('small', 'min-h-10 min-w-24 shrink-0')}
    >
      {added && <Check className="h-4 w-4" aria-hidden />}
      {added ? 'Added' : children}
    </button>
  )
}

function Measures({ datasetId, widgets, onAdd, onReplace }: Pick<Props, 'widgets' | 'onAdd' | 'onReplace'> & { datasetId: string }) {
  const { data, isError, refetch } = useDataset(datasetId)
  if (!data) return isError ? <Failed onRetry={() => refetch()} /> : <Rows />
  const metrics = data.pulse?.metrics ?? []
  const grain = data.pulse?.grain ?? 'period'
  if (!metrics.length) {
    return (
      <p className="max-w-prose leading-relaxed text-ink-mute">
        {data.pulse?.reason === 'no_dates'
          ? 'This dataset has no date column, so there is no latest period to show. Add a chart from it instead.'
          : 'This dataset does not reach far enough back to compare two full periods yet. Add a chart from it instead.'}
      </p>
    )
  }
  const has = (measure: string, view: 'number' | 'trend') =>
    widgets.some((w) => w.type === 'kpi_card' && w.config.dataset_id === datasetId && w.config.measure === measure && (w.config.view ?? 'number') === view)
  const config = (m: PulseMetric, view: 'number' | 'trend'): FigureConfig => ({ dataset_id: datasetId, measure: m.key, label: m.label, view })
  const add = (m: PulseMetric, view: 'number' | 'trend') =>
    onAdd({ id: genId(), type: 'kpi_card', size: view === 'trend' ? 12 : 4, config: config(m, view) })
  return (
    <ul className="border-t border-ink/20">
      {metrics.map((m) => (
        <li key={m.key} className="flex flex-wrap items-center justify-between gap-x-5 gap-y-3 border-b border-ink/20 py-3">
          <div className="min-w-0">
            <p className="font-medium">{m.label}</p>
            <p className="tabular text-sm text-ink-mute">
              {formatMeasure(m.current, m.format, m.currency)}
              {m.change_pct != null && `, ${formatChange(m.change_pct)} on the ${grain} before`}
            </p>
          </div>
          {onReplace ? (
            <button type="button" onClick={() => onReplace(config(m, 'number'))} aria-label={`Use ${m.label}`} className={action('small', 'min-h-10')}>
              Use this
            </button>
          ) : (
            <div className="flex gap-2">
              <AddButton added={has(m.key, 'number')} label={`Add ${m.label} as a number`} onClick={() => add(m, 'number')}>Number</AddButton>
              {m.series.length > 2 && (
                <AddButton added={has(m.key, 'trend')} label={`Add the ${m.label} trend`} onClick={() => add(m, 'trend')}>Trend</AddButton>
              )}
            </div>
          )}
        </li>
      ))}
    </ul>
  )
}

function Answers({ datasetId, widgets, onAdd }: Pick<Props, 'widgets' | 'onAdd'> & { datasetId: string }) {
  const { data, isError, refetch } = useQueryHistory(datasetId)
  if (!data) return isError ? <Failed onRetry={() => refetch()} /> : <Rows />
  const answers = recentAnswers(data)
  if (!answers.length) {
    return (
      <div className="max-w-prose">
        <p className="leading-relaxed text-ink-mute">
          Nobody has asked this dataset a question yet. Ask one, and its answer can be added here as a chart.
        </p>
        <Link href={`/ask?dataset=${datasetId}`} className={action('small', 'mt-4 min-h-10')}>Ask a question</Link>
      </div>
    )
  }
  const on = new Set(widgets.flatMap((w) => (w.type === 'chart' ? [w.query_id] : [])))
  return (
    <ul className="border-t border-ink/20">
      {answers.map((q) => {
        const title = answerTitle(q)
        return (
          <li key={q.id} className="flex items-center justify-between gap-5 border-b border-ink/20 py-3">
            <div className="min-w-0">
              <p className="break-words font-medium">{title}</p>
              <p className="text-sm text-ink-mute">Asked {relativeTime(q.created_at)}</p>
            </div>
            <AddButton
              added={on.has(q.id)}
              label={`Add ${title}`}
              onClick={() => onAdd({ id: genId(), type: 'chart', size: 6, query_id: q.id })}
            >
              Add
            </AddButton>
          </li>
        )
      })}
    </ul>
  )
}
