'use client'

import { Fragment, type ReactNode } from 'react'

import { replacement } from '@/components/documents/corrected'
import { found, STATUS } from '@/components/documents/status'
import type { CheckedFigure } from '@/lib/api'
import { cn } from '@/lib/utils'

/** The person's own words, with every figure marked. A figure still being checked is a black bar. */
export function MarkedText({ text, figures, selected, onSelect }: {
  text: string
  figures: CheckedFigure[]
  selected: string | null
  onSelect: (id: string) => void
}) {
  // The server counts characters and JavaScript counts halves of some of them.
  const letters = Array.from(text)
  const slice = (from: number, to?: number) => letters.slice(from, to).join('')
  const parts: ReactNode[] = []
  let at = 0
  for (const f of figures) {
    parts.push(<Fragment key={`t${at}`}>{slice(at, f.start)}</Fragment>)
    // Keep a comma or full stop on the same line as its figure.
    const tail = /^[.,;:!?)%]+/.exec(slice(f.end, f.end + 4))?.[0] ?? ''
    parts.push(
      <span key={f.id} className="whitespace-nowrap">
        <Mark
          figure={f}
          // As the copied text has it. Where a number alone does not mend the sentence, what the data found.
          says={f.status === 'mismatch' ? replacement(letters, f) ?? found(f, f.readings[0]) : null}
          selected={selected === f.id}
          onSelect={onSelect}
        />{tail}
      </span>,
    )
    at = f.end + tail.length
  }
  parts.push(<Fragment key="end">{slice(at)}</Fragment>)
  return <div className="whitespace-pre-wrap break-words text-lg leading-[2.1] md:text-xl md:leading-[2.1]">{parts}</div>
}

/** The outcome is written out for screen readers, and shown by an icon and a line style as well as colour. */
function Mark({ figure: f, says, selected, onSelect }: {
  figure: CheckedFigure
  says: string | null
  selected: boolean
  onSelect: (id: string) => void
}) {
  if (f.status === 'waiting') {
    return (
      <>
        <span className="animate-pulse bg-ink text-transparent motion-reduce:animate-none" aria-hidden>{f.text}</span>
        <span className="sr-only">{f.text}, still being checked</span>
      </>
    )
  }
  const { Icon, label, mark } = STATUS[f.status]
  return (
    <button
      type="button"
      id={`figure-${f.id}`}
      onClick={() => onSelect(f.id)}
      aria-pressed={selected}
      aria-label={`${f.text}. ${label}${says ? `, it says ${says}` : ''}`}
      className={cn(
        'relative inline-flex scroll-mt-32 items-center gap-1 whitespace-nowrap border-b-2 px-1 font-semibold leading-snug',
        'duration-200 animate-in fade-in-0 zoom-in-110 motion-reduce:animate-none',
        'before:absolute before:-inset-y-1.5 before:inset-x-0', // easier to hit with a finger
        'hover:bg-ink hover:text-paper-card focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink',
        mark,
        selected && 'bg-ink text-paper-card',
      )}
    >
      <span className={cn(says && 'line-through decoration-2')}>{f.text}</span>
      {says && <span>{says}</span>}
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden />
    </button>
  )
}
