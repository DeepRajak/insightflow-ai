'use client'

import { useState } from 'react'

import { NeedsData } from '@/components/brief/needs-data'
import { action } from '@/components/shared/action'
import { FIELD } from '@/components/shared/field'
import { useDatasets } from '@/hooks/use-datasets'
import { useStarter } from './starter'
import type { AddKind } from './add-dialog'
import type { Widget } from './types'

/** What an editor sees on a dashboard with nothing on it: fill it in one go, or piece by piece. */
export function EmptyBoard({
  onStart,
  onAdd,
  onNote,
}: {
  onStart: (widgets: Widget[]) => void
  onAdd: (kind: AddKind) => void
  onNote: () => void
}) {
  const { data, isError, refetch } = useDatasets()
  const ready = data?.filter((d) => d.eda_status === 'done') ?? []
  const noData = data && !ready.length
  return (
    <section className="grid border border-ink bg-paper-card lg:grid-cols-2">
      <div className="p-6 md:p-10">
        <h2 className="heading-display text-3xl">Nothing on it yet</h2>
        {noData ? (
          <NeedsData className="mt-4" />
        ) : (
          <>
            <p className="mt-3 max-w-md leading-relaxed text-ink-mute">
              Start with what a dataset already shows: its main figures, their trend, and the answers people have asked for.
            </p>
            {isError && !data ? (
              <div role="alert" className="mt-5">
                <p>Your datasets did not load. The server may still be waking up.</p>
                <button type="button" onClick={() => refetch()} className={action('small', 'mt-3 min-h-10')}>Try again</button>
              </div>
            ) : ready.length ? (
              <Start datasets={ready} onStart={onStart} />
            ) : (
              <div className="mt-5 h-40 max-w-md animate-pulse bg-ink/5" role="status" aria-label="Loading your datasets" />
            )}
          </>
        )}
      </div>
      <div className="border-t border-ink/20 p-6 md:p-10 lg:border-l lg:border-t-0">
        <h2 className="heading-display text-3xl">Or add things one by one</h2>
        <dl className="mt-4 divide-y divide-ink/15 border-y border-ink/15">
          {([
            ['Figure', 'One measure, such as revenue, for the latest full period.', () => onAdd('figure')],
            ['Chart', 'A recent answer to a question, kept up to date.', () => onAdd('chart')],
            ['Note', 'A few words on what a reader is looking at.', onNote],
          ] as const).map(([name, text, add]) => (
            <div key={name} className="flex items-center justify-between gap-5 py-4">
              <div>
                <dt className="font-medium">{name}</dt>
                <dd className="text-sm text-ink-mute">{text}</dd>
              </div>
              <button
                type="button"
                onClick={add}
                aria-label={`Add a ${name.toLowerCase()}`}
                className={action('small', 'min-h-10 shrink-0')}
              >
                Add
              </button>
            </div>
          ))}
        </dl>
      </div>
    </section>
  )
}

function Start({ datasets, onStart }: { datasets: Array<{ id: string; name: string }>; onStart: (widgets: Widget[]) => void }) {
  const [picked, setPicked] = useState('')
  const from = picked || datasets[0].id
  const { starter, isError, retry } = useStarter(from)
  return (
    <div className="mt-5 max-w-md space-y-4">
      <label className="block text-sm font-medium">
        Dataset
        <select className={FIELD} value={from} onChange={(e) => setPicked(e.target.value)}>
          {datasets.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
        </select>
      </label>
      <p className="min-h-12 text-sm leading-relaxed text-ink-mute" aria-live="polite">
        {isError ? 'This dataset did not load.' : starter?.text ?? 'Looking at what this dataset has…'}
      </p>
      {isError ? (
        <button type="button" onClick={retry} className={action('secondary')}>Try again</button>
      ) : (
        <button
          type="button"
          disabled={!starter?.widgets.length}
          onClick={() => starter && onStart(starter.widgets)}
          className={action('primary')}
        >
          Fill the dashboard
        </button>
      )}
    </div>
  )
}
