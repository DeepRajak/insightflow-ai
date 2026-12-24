'use client'

import { useState } from 'react'

import { FormError } from '@/components/brief/form-error'
import { NeedsData } from '@/components/brief/needs-data'
import { action } from '@/components/shared/action'
import { FIELD, PANEL } from '@/components/shared/field'
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger,
} from '@/components/ui/dialog'
import { problemText, useDatasets } from '@/hooks/use-datasets'
import { useInvestigateOptions, useStartInvestigation } from '@/hooks/use-investigations'
import type { StartInvestigation } from '@/lib/api'

/** Choose what to look into. With `datasetId` set, the dataset is fixed. */
export function StartInvestigationDialog({
  datasetId,
  children,
}: {
  datasetId?: string
  children: React.ReactNode
}) {
  const [open, setOpen] = useState(false)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>{children}</DialogTrigger>
      <DialogContent className={PANEL}>
        <DialogHeader>
          <DialogTitle className="heading-display pr-8 text-3xl">What changed?</DialogTitle>
          <DialogDescription className="text-base text-ink-mute">
            Pick a measure. InsightFlow splits the change every way it can, then tries to prove itself wrong.
          </DialogDescription>
        </DialogHeader>
        <Form datasetId={datasetId} />
      </DialogContent>
    </Dialog>
  )
}

function Form({ datasetId }: { datasetId?: string }) {
  const { data: datasets, isError: noList, refetch: listAgain } = useDatasets()
  const ready = datasets?.filter((d) => d.eda_status === 'done') ?? []
  const [picked, setPicked] = useState('')
  const dataset = datasetId ?? (picked || ready[0]?.id || '')
  const { data: options, isError, error, refetch } = useInvestigateOptions(dataset, Boolean(dataset))
  const start = useStartInvestigation()
  const starting = start.isPending || start.isSuccess

  function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    const text = (name: string) => (form.get(name) as string)?.trim() || undefined
    start.mutate({
      dataset_id: dataset,
      metric: text('metric'),
      grain: text('grain') as StartInvestigation['grain'],
      period: text('period'),
      compare_to: text('compare_to') as StartInvestigation['compare_to'],
    })
  }

  if (!datasetId && noList && !datasets) {
    return <FormError onRetry={() => listAgain()}>Your datasets did not load. The server may be waking up.</FormError>
  }
  if (datasets && !datasetId && !ready.length) return <NeedsData className="py-2" />
  return (
    <form onSubmit={submit} className="space-y-4">
      {!datasetId && (
        <label className="block text-sm font-medium">
          Dataset
          <select className={FIELD} value={dataset} disabled={!datasets} onChange={(e) => setPicked(e.target.value)}>
            {!datasets && <option value="">Loading…</option>}
            {ready.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          </select>
        </label>
      )}
      {isError && !options ? (
        <FormError onRetry={() => refetch()}>
          {problemText(error, 'This dataset did not load. The server may be busy or waking up.')}
        </FormError>
      ) : !options ? (
        <div className="h-[21rem] animate-pulse bg-ink/5 motion-reduce:animate-none" aria-busy="true" aria-label="Loading the measures" />
      ) : !options.available ? (
        <p>{options.reason}</p>
      ) : (
        // Keyed, so the defaults follow the dataset.
        <div key={dataset} className="space-y-4">
          <label className="block text-sm font-medium">
            Measure
            <select name="metric" className={FIELD}>
              {options.measures.map((m) => <option key={m.key} value={m.key}>{m.label}</option>)}
            </select>
          </label>
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="block text-sm font-medium">
              Look at each
              <select name="grain" className={FIELD} defaultValue={options.grain}>
                <option value="day">Day</option>
                <option value="week">Week</option>
                <option value="month">Month</option>
              </select>
            </label>
            <label className="block text-sm font-medium">
              Compare with
              <select name="compare_to" className={FIELD} defaultValue="previous">
                <option value="previous">The period before</option>
                <option value="year_ago">The same period last year</option>
              </select>
            </label>
          </div>
          <label className="block text-sm font-medium">
            A date in the period you mean
            <input type="date" name="period" className={FIELD} aria-describedby="period-hint" />
          </label>
          <p id="period-hint" className="text-sm text-ink-mute">
            Leave it empty for the latest complete one{options.period ? `, ${options.period.phrase}` : ''}.
          </p>
          <button type="submit" disabled={starting} className={action('primary', 'w-full')}>
            {starting ? 'Starting…' : 'Investigate'}
          </button>
        </div>
      )}
    </form>
  )
}
