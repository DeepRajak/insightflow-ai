'use client'

import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { toast } from 'sonner'

import { action } from '@/components/shared/action'
import { loadStarted, problemText, useAiContext } from '@/hooks/use-datasets'
import { api, type AiContext } from '@/lib/api'
import { cn } from '@/lib/utils'
import { count } from './facts'
import { Explained, Near, PartError } from './section'

/** "Phone numbers" to "phone numbers", but "IP addresses" stays. */
const lower = (s: string) => (/^[A-Z]{2}/.test(s) ? s : s[0].toLowerCase() + s.slice(1))

interface Props {
  id: string
  /** Known before the columns themselves are, so their place can be held. */
  columnCount: number
  canEdit: boolean
  /** A load is running, and the server takes no changes until it ends. */
  reading: boolean
}

/** Which columns the AI may read, and word for word what it is told. */
export function Privacy(props: Props) {
  const waiting = <Waiting rows={props.columnCount} canEdit={props.canEdit} />
  return (
    <Explained
      about={
        <>
          <p>
            A kept column is used for counting and joining on our side, but its values never go to the model, and answers
            that would show them are not sent back to it. Names, emails, phone numbers and the like are found for you.
          </p>
          <p>
            This is about the AI, not about people: everyone in the workspace still sees the data. A change counts from
            now on, so older findings may still mention a value. Anything typed into a question is sent as typed.
          </p>
        </>
      }
    >
      <Near waiting={waiting}><Choices {...props} waiting={waiting} /></Near>
    </Explained>
  )
}

/** The same rows, empty. */
function Waiting({ rows, canEdit }: { rows: number; canEdit: boolean }) {
  return (
    <div aria-hidden>
      <div className="grid border-t border-ink/20 sm:grid-cols-2 sm:gap-x-10">
        {Array.from({ length: rows }, (_, i) => (
          <div key={i} className="flex h-[2.8125rem] items-center border-b border-ink/20">
            <div className="h-4 w-1/2 animate-pulse bg-ink/10 motion-reduce:animate-none" />
          </div>
        ))}
      </div>
      <div className={canEdit ? 'h-[6.375rem]' : 'h-11'} />
    </div>
  )
}

function Choices({ id, canEdit, reading, waiting }: Props & { waiting: React.ReactNode }) {
  const { data, isError, refetch } = useAiContext(id)
  const [closed, setClosed] = useState(0)
  if (!data) return isError ? <PartError what="the columns" onRetry={() => refetch()} /> : waiting
  return (
    <>
      <Columns id={id} columns={data.columns} canEdit={canEdit} reading={reading} onClosed={setClosed} />
      {closed > 0 && (
        <p role="status" className="mt-4 max-w-2xl border-l-2 border-ink pl-4 leading-relaxed">
          {closed === 1
            ? 'One public link showed a column you just kept, so it was closed. People who have it can no longer open it.'
            : `${closed} public links showed a column you just kept, so they were closed. People who have them can no longer open them.`}{' '}
          Share again to make a new link without it.
        </p>
      )}
      <details className="mt-4">
        <summary className="w-fit cursor-pointer py-2.5 text-sm text-ink-mute underline decoration-ink/30 underline-offset-4 hover:text-ink">
          See what the AI is told about this dataset
        </summary>
        <pre tabIndex={0} aria-label="What the AI is told" className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap break-words border border-ink bg-ink p-5 font-mono text-xs leading-relaxed text-paper focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink">{data.context}</pre>
      </details>
    </>
  )
}

function Columns({ id, columns, canEdit, reading, onClosed }: {
  id: string; columns: AiContext['columns']; canEdit: boolean; reading: boolean; onClosed: (links: number) => void
}) {
  const qc = useQueryClient()
  /** Only what this person changed, so a new load can move the rest. */
  const [picks, setPicks] = useState<Record<string, boolean>>({})
  const kept = (c: AiContext['columns'][number]) => picks[c.name] ?? c.hidden
  const changed = columns.filter((c) => kept(c) !== c.hidden)
  const save = useMutation({
    mutationFn: () => api.datasets.setPrivacy(id, Object.fromEntries(changed.map((c) => [c.name, kept(c)]))),
    onSuccess: ({ links_closed: closed = 0 }) => {
      onClosed(closed)
      toast.success(
        closed ? `Saved, and ${count(closed, 'public link')} closed. The data is being read again.` : 'Saved. The data is being read again.',
      )
      qc.setQueryData<AiContext>(['dataset', id, 'ai-context'], (was) =>
        was && { ...was, columns: was.columns.map((c) => ({ ...c, hidden: kept(c) })) })
      setPicks({})
      loadStarted(qc, id)
    },
    onError: (e) => toast.error(problemText(e, 'Could not save')),
  })
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault()
        save.mutate()
      }}
    >
      <ul className="grid border-t border-ink/20 sm:grid-cols-2 sm:gap-x-10">
        {columns.map((c) => {
          const on = kept(c)
          return (
            <li key={c.name} className="border-b border-ink/20">
              <label className={cn('flex items-baseline gap-3 py-2.5', canEdit && 'cursor-pointer')}>
                <input
                  type="checkbox"
                  checked={on}
                  disabled={!canEdit || save.isPending || reading}
                  onChange={(e) => setPicks((was) => ({ ...was, [c.name]: e.target.checked }))}
                  className="h-4 w-4 shrink-0 translate-y-0.5 accent-ink"
                />
                <span className="min-w-0 flex-1 break-words">{c.name}</span>
                <span className="text-right text-sm text-ink-mute">
                  {on ? (c.hidden && c.reason && c.source !== 'person' ? `Kept, ${lower(c.reason)}` : 'Kept') : 'Shown'}
                </span>
              </label>
            </li>
          )
        })}
      </ul>
      {canEdit && (
        <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2">
          <button type="submit" disabled={!changed.length || save.isPending || reading} className={action('secondary')}>
            {save.isPending ? 'Saving…' : 'Save choices'}
          </button>
          {reading ? (
            <p className="text-sm text-ink-mute">You can change these once the data has been read.</p>
          ) : changed.length > 0 && (
            <p className="max-w-md text-sm text-ink-mute">
              Saving reads the data again, which takes a few seconds.
              {changed.some(kept) && ' Public links that show a column you keep are closed.'}
            </p>
          )}
        </div>
      )}
    </form>
  )
}
