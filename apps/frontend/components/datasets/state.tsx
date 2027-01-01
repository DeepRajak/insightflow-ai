'use client'

import { Check, Loader2 } from 'lucide-react'
import type { ReactNode } from 'react'

import { action } from '@/components/shared/action'
import { useReload } from '@/hooks/use-datasets'
import type { DatasetDetail } from '@/lib/api'
import { cn, parseTime } from '@/lib/utils'
import { hasFigures, sourceOf } from './facts'
import { NewerFile } from './newer-file'

function Trouble({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section role="alert" className="border-l-2 border-ink pl-5">
      <h2 className="heading-display text-2xl">{title}</h2>
      <div className="mt-2 max-w-2xl space-y-3 leading-relaxed">{children}</div>
    </section>
  )
}

function TryAgain({ data, label = 'Try again', main }: { data: DatasetDetail; label?: string; main?: boolean }) {
  const reload = useReload(data.id)
  return (
    <button type="button" onClick={() => reload.mutate()} disabled={reload.isPending} className={action(main ? 'primary' : 'secondary')}>
      {reload.isPending ? 'Starting…' : label}
    </button>
  )
}

/** The first load, while there is nothing else to show. */
export function FirstLoad({ data }: { data: DatasetDetail }) {
  // The size is saved once the rows have been read and checked, before the figures are worked out.
  const read = data.row_count != null
  const steps = [
    { text: read ? `Read ${data.row_count?.toLocaleString('en-US')} rows` : 'Reading the rows', done: read },
    { text: 'Checking every column for gaps, repeats and dates', done: read },
    { text: 'Working out the figures and looking for changes', done: false },
  ]
  const now = steps.findIndex((s) => !s.done)
  return (
    <section role="status" className="min-h-[16rem]">
      <h2 className="heading-display text-3xl">Reading and checking the data</h2>
      <p className="mt-2 max-w-xl leading-relaxed text-ink-mute">
        Usually under a minute, up to two for a large file. The page shows it by itself, and it carries on if you leave.
      </p>
      <ol className="mt-6 space-y-3">
        {steps.map((s, i) => (
          <li key={i} className={cn('flex items-center gap-3', i > now && 'text-ink-mute')}>
            {s.done ? (
              <Check className="h-5 w-5 text-forest" aria-label="Done" />
            ) : i === now ? (
              <Loader2 className="h-5 w-5 animate-spin motion-reduce:animate-none" aria-label="Now" />
            ) : (
              <span className="mx-[7px] h-1.5 w-1.5 bg-ink/40" aria-hidden />
            )}
            {s.text}
          </li>
        ))}
      </ol>
    </section>
  )
}

export function TakingLong({ data, canEdit }: { data: DatasetDetail; canEdit: boolean }) {
  return (
    <Trouble title="This is taking longer than it should">
      <p>It may still finish by itself. The server may also have stopped part way.</p>
      {canEdit && (
        <>
          <p>Trying again starts the load over, unless the server is still busy with this one. Nothing you set up is lost.</p>
          <TryAgain data={data} />
        </>
      )}
    </Trouble>
  )
}

/** The load ended without an answer: a file that cannot be read, a source that is down, or a restart. */
export function LoadFailed({ data, canEdit }: { data: DatasetDetail; canEdit: boolean }) {
  const { connected } = sourceOf(data)
  const older = hasFigures(data)
  return (
    <Trouble title={older ? 'The last load did not finish' : 'This data could not be loaded'}>
      <p>{data.ai_summary || 'The server did not say why.'}</p>
      <p className="text-ink-mute">
        {older && 'What is below comes from the load before. Questions work again after the next good one. '}
        {connected
          ? 'If it fails again, check that the source is running and that its login still works.'
          : 'If it fails again, check that the file opens in a spreadsheet, save it as CSV and upload that.'}
      </p>
      {canEdit && (
        <div className="flex flex-wrap items-center gap-3">
          <TryAgain data={data} main />
          {!connected && !older && <NewerFile id={data.id} label="Upload another file" />}
        </div>
      )}
    </Trouble>
  )
}

/** Loaded before, but the last try brought nothing new: the source is silent, or the load stopped. The figures are old and say so. */
export function SourceStopped({ data, canEdit }: { data: DatasetDetail; canEdit: boolean }) {
  const { connected } = sourceOf(data)
  const loaded = data.last_refreshed ? parseTime(data.last_refreshed) : null
  const on = loaded?.toLocaleString('en-GB', { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' })
  return (
    <Trouble title={!connected ? 'The last load did not finish' : on ? `Nothing new from this source since ${on}` : 'This source brought nothing new'}>
      <p>{data.source_error}</p>
      <p className="text-ink-mute">
        {connected
          ? 'Every figure here is from the load before, until one works. Check that the source is running and that its login still works, then load it again.'
          : `Every figure here is from the load before${on ? `, on ${on}` : ''}. Load it again, or upload the file once more.`}
      </p>
      {canEdit && <TryAgain data={data} label="Load it again" main />}
    </Trouble>
  )
}
