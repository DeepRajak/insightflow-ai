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
import { useCreateGoal, useGoalOptions, useUpdateGoal } from '@/hooks/use-goals'
import type { Goal, GoalOptions } from '@/lib/api'
import { formatMeasure } from '@/lib/utils'
import { goalName } from './status'

export function GoalDialog({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>{children}</DialogTrigger>
      <DialogContent className={PANEL}>
        <DialogHeader>
          <DialogTitle className="heading-display pr-8 text-3xl">Set a goal</DialogTitle>
          <DialogDescription className="text-base text-ink-mute">
            It starts again each week or month. The forecast is tested on your own past before you see it.
          </DialogDescription>
        </DialogHeader>
        <PickDataset onDone={() => setOpen(false)} />
      </DialogContent>
    </Dialog>
  )
}

function PickDataset({ onDone }: { onDone: () => void }) {
  const { data: datasets, isError: noList, refetch: listAgain } = useDatasets()
  const ready = datasets?.filter((d) => d.eda_status === 'done') ?? []
  const [picked, setPicked] = useState('')
  const dataset = picked || ready[0]?.id || ''
  const { data: options, isError, error, refetch } = useGoalOptions(dataset)

  if (noList && !datasets) {
    return <FormError onRetry={() => listAgain()}>Your datasets did not load. The server may be waking up.</FormError>
  }
  if (datasets && !ready.length) return <NeedsData className="py-2" />
  return (
    <div className="space-y-4">
      <label className="block text-sm font-medium">
        Dataset
        <select className={FIELD} value={dataset} disabled={!datasets} onChange={(e) => setPicked(e.target.value)}>
          {!datasets && <option value="">Loading…</option>}
          {ready.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </select>
      </label>
      {isError && !options ? (
        <FormError onRetry={() => refetch()}>
          {problemText(error, 'This dataset did not load. The server may be busy or waking up.')}
        </FormError>
      ) : !options ? (
        <div className="h-80 animate-pulse bg-ink/5 motion-reduce:animate-none" aria-busy="true" aria-label="Loading the measures" />
      ) : !options.measures.length ? (
        <p>{options.reason}</p>
      ) : (
        <Form key={dataset} dataset={dataset} measures={options.measures} onDone={onDone} />
      )}
    </div>
  )
}

function Form({ dataset, measures, onDone }: { dataset: string; measures: GoalOptions['measures']; onDone: () => void }) {
  const [key, setKey] = useState(measures[0].key)
  const [grain, setGrain] = useState<'week' | 'month'>('month')
  const create = useCreateGoal()
  const measure = measures.find((m) => m.key === key) ?? measures[0]
  const recent = measure.recent[grain] ?? []
  const show = (v: number) => formatMeasure(v, measure.format, measure.currency)

  function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    create.mutate(
      { dataset_id: dataset, metric: key, grain, target: Number(form.get('target')), direction: form.get('direction') as Goal['direction'] },
      { onSuccess: onDone },
    )
  }
  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="block text-sm font-medium">
          Measure
          <select className={FIELD} value={key} onChange={(e) => setKey(e.target.value)}>
            {measures.map((m) => <option key={m.key} value={m.key}>{m.label}</option>)}
          </select>
        </label>
        <label className="block text-sm font-medium">
          Every
          <select className={FIELD} value={grain} onChange={(e) => setGrain(e.target.value as 'week' | 'month')}>
            <option value="month">Month</option>
            <option value="week">Week</option>
          </select>
        </label>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <label className="block text-sm font-medium">
          Aim for
          <select name="direction" className={FIELD} defaultValue="at_least">
            <option value="at_least">At least</option>
            <option value="at_most">At most</option>
          </select>
        </label>
        <label className="block text-sm font-medium">
          Amount
          <input
            name="target" type="number" inputMode="decimal" min="0.01" step="any" required className={FIELD}
            aria-describedby="recent-amounts"
          />
        </label>
      </div>
      {recent.length > 0 && (
        <div id="recent-amounts" className="border-t border-ink/20 pt-3 text-sm">
          <p className="text-ink-mute">For reference, the last full {grain}s came to</p>
          <dl className="mt-1">
            {recent.slice(-4).map((r) => (
              <div key={r.label} className="flex justify-between gap-4 py-0.5">
                <dt className="first-letter:uppercase">{r.label}</dt>
                <dd className="tabular font-medium">{show(r.value)}</dd>
              </div>
            ))}
          </dl>
        </div>
      )}
      <button type="submit" disabled={create.isPending || create.isSuccess} className={action('primary', 'w-full')}>
        {create.isPending ? 'Working it out…' : 'Set goal'}
      </button>
    </form>
  )
}

export function ChangeGoalDialog({ goal, children }: { goal: Goal; children: React.ReactNode }) {
  const [open, setOpen] = useState(false)
  const update = useUpdateGoal()
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>{children}</DialogTrigger>
      <DialogContent className={PANEL}>
        <DialogHeader>
          <DialogTitle className="heading-display pr-8 text-3xl">Change the goal</DialogTitle>
          <DialogDescription className="text-base text-ink-mute">{goalName(goal)}</DialogDescription>
        </DialogHeader>
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            const target = Number(new FormData(e.currentTarget).get('target'))
            update.mutate({ id: goal.id, target }, { onSuccess: () => setOpen(false) })
          }}
        >
          <label className="block text-sm font-medium">
            {goal.direction === 'at_most' ? 'At most' : 'At least'}
            <input name="target" type="number" inputMode="decimal" min="0.01" step="any" required defaultValue={goal.target} className={FIELD} />
          </label>
          <button type="submit" disabled={update.isPending} className={action('primary', 'w-full')}>
            {update.isPending ? 'Saving…' : 'Save goal'}
          </button>
        </form>
      </DialogContent>
    </Dialog>
  )
}
