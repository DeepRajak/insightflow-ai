'use client'

import Link from 'next/link'
import { useEffect, useRef, useState, type FormEvent } from 'react'

import { action } from '@/components/shared/action'
import { FIELD } from '@/components/shared/field'
import { useCurrentUser } from '@/hooks/use-current-user'
import { problemText } from '@/hooks/use-datasets'
import { useSetOutcome } from '@/hooks/use-investigations'
import type { InvestigationDetail, Outcome as Ending } from '@/lib/api'
import { cn, parseTime } from '@/lib/utils'

const MOST = 500
const longDate = (iso: string) =>
  parseTime(iso).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })

/** "in the week of 5 Oct", "in October 2026", "on 5 Oct 2026" */
const when = (period: string) =>
  /^(in|on) /.test(period) ? period : /^\d/.test(period) ? `on ${period}` : `in ${/^week /i.test(period) ? 'the ' : ''}${period}`

/** Whether there is anything to show, so the page can leave out the box around it. */
export const hasOutcome = (item: InvestigationDetail, canEdit: boolean) =>
  // Undefined until the server knows about endings.
  Boolean(item.earlier?.length || item.outcome || (canEdit && item.outcome === null))

/** How it ended last time, and what this one turned out to be. Never on a shared link: it can name people. */
export function Outcome({ item, canEdit }: { item: InvestigationDetail; canEdit: boolean }) {
  return (
    <div className="space-y-6">
      {Boolean(item.earlier?.length) && (
        <ul className="space-y-2 leading-relaxed">
          {item.earlier?.slice(0, 3).map((e, i) => (
            <li key={e.id} className="break-words">
              {i ? 'Before that' : 'Last time'}, {when(e.period)}: <span className="font-medium">{e.outcome}</span>{' '}
              <Link
                href={`/investigations/${e.id}`}
                aria-label={`Read that investigation: ${e.title}`}
                className="link whitespace-nowrap text-sm text-ink-mute hover:text-ink"
              >
                Read it
              </Link>
            </li>
          ))}
        </ul>
      )}
      {(item.outcome || (canEdit && item.outcome === null)) && <Write id={item.id} saved={item.outcome} canEdit={canEdit} />}
    </div>
  )
}

function Write({ id, saved, canEdit }: { id: string; saved: Ending | null; canEdit: boolean }) {
  const { user } = useCurrentUser()
  const save = useSetOutcome(id)
  const [draft, setDraft] = useState<string | null>(null) // null while nobody is writing
  const [sent, setSent] = useState('')
  const focus = useRef<HTMLElement | null>(null)
  const moved = useRef(false)

  // What was sent is shown at once. If it is refused, `saved` still holds what was there before.
  const shown = save.isPending
    ? save.variables ? { text: save.variables, by: user?.name ?? null, at: sent } : null
    : saved
  const writing = canEdit && (save.isPending ? !shown : draft !== null || !shown)

  // The button that was pressed goes away with its form, so the keyboard is taken to what replaced it.
  useEffect(() => {
    if (!moved.current) return
    moved.current = false
    focus.current?.focus()
  }, [writing])

  function send(text: string | null) {
    setSent(new Date().toISOString())
    moved.current = true
    save.mutate(text, {
      onSuccess: () => setDraft(null),
      onError: () => {
        moved.current = true
      },
    })
  }
  function submit(e: FormEvent) {
    e.preventDefault()
    const text = draft?.trim()
    if (!text || save.isPending) return
    if (text === saved?.text) edit(null)
    else send(text)
  }
  function edit(text: string | null) {
    moved.current = true
    save.reset()
    setDraft(text)
  }

  const error = save.isError && (
    <p id="outcome-error" role="alert" className="mt-2 text-sm leading-relaxed">
      <span className="font-medium">Not saved.</span> {problemText(save.error, 'Try again.')}
    </p>
  )

  if (!writing) {
    return (
      shown && (
        <div>
          <p className="text-sm text-ink-mute">What it turned out to be</p>
          <p className="mt-1 break-words text-lg font-medium leading-relaxed">{shown.text}</p>
          <div className="mt-1 flex flex-wrap items-center gap-x-5 text-sm text-ink-mute">
            <p className="py-1.5">{shown.by ? `${shown.by}, ` : ''}{longDate(shown.at)}</p>
            {canEdit && (
              <>
                <button
                  ref={(el) => { focus.current = el }}
                  type="button"
                  onClick={() => !save.isPending && edit(shown.text)}
                  className={action('quiet')}
                >
                  Change it
                </button>
                <button type="button" onClick={() => !save.isPending && send(null)} className={action('quiet')}>
                  Take it away
                </button>
              </>
            )}
          </div>
          {error}
        </div>
      )
    )
  }
  return (
    <form onSubmit={submit}>
      <label htmlFor="outcome" className="font-semibold">What did it turn out to be?</label>
      <div className="mt-2 flex flex-wrap items-center gap-2">
        <input
          ref={(el) => { focus.current = el }}
          id="outcome"
          type="text"
          value={draft ?? ''}
          onChange={(e) => setDraft(e.target.value)}
          maxLength={MOST}
          autoComplete="off"
          enterKeyHint="done"
          aria-invalid={save.isError || undefined}
          aria-describedby={save.isError ? 'outcome-error outcome-hint' : 'outcome-hint'}
          className={cn(FIELD, 'mt-0 w-auto min-w-0 flex-1 basis-40')}
        />
        <button type="submit" disabled={save.isPending || !draft?.trim()} className={action('secondary')}>Save</button>
        {saved && !save.isPending && (
          <button type="button" onClick={() => edit(null)} className={action('quiet', 'px-2')}>Cancel</button>
        )}
      </div>
      {error}
      <p id="outcome-hint" className="mt-2 text-sm leading-relaxed text-ink-mute">
        One line for whoever reads this next, such as “Out of stock for four days”. Shared links leave it out.
      </p>
    </form>
  )
}
