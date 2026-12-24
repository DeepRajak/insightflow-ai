import type { ReactNode } from 'react'

import { STATUS } from '@/components/documents/status'
import { cn } from '@/lib/utils'

/** What comes back from a check, on a made-up report, for someone who has not made one yet. */
export function MarkedExample({ className }: { className?: string }) {
  return (
    <figure className={cn('border border-ink bg-paper-card p-6 md:p-7', className)}>
      <figcaption className="text-sm text-ink-mute">What you get back, from a made-up shop</figcaption>
      <p className="mt-4 text-lg leading-[2.1]">
        Revenue came to <Mark as="match">25,268</Mark> in the week of 14 December, down{' '}
        <Mark as="mismatch" instead="12.6%">21.4%</Mark> on the week before. We expect <Mark as="unknown">135,000</Mark> in January.
      </p>
      <ul className="mt-5 space-y-2 border-t border-ink/20 pt-5 text-sm leading-relaxed">
        <Line as="match">The data says the same.</Line>
        <Line as="mismatch">The data says 12.6%, and you can read the query.</Line>
        <Line as="unknown">A forecast is not in the data.</Line>
      </ul>
    </figure>
  )
}

type Kind = 'match' | 'mismatch' | 'unknown'

function Mark({ as, instead, children }: { as: Kind; instead?: string; children: ReactNode }) {
  const { Icon, label, mark } = STATUS[as]
  return (
    <span className={cn('inline-flex items-center gap-1 whitespace-nowrap border-b-2 px-1 font-semibold leading-snug', mark)}>
      <span className={cn(instead && 'line-through decoration-2')}>{children}</span>
      {instead && <span>{instead}</span>}
      <Icon className="h-3.5 w-3.5 shrink-0" aria-hidden />
      <span className="sr-only">({label})</span>
    </span>
  )
}

function Line({ as, children }: { as: Kind; children: ReactNode }) {
  const { Icon } = STATUS[as]
  return (
    <li className="flex gap-2.5">
      <Icon className={cn('mt-1 h-3.5 w-3.5 shrink-0', as === 'mismatch' && 'text-vermillion-ink')} aria-hidden />
      {children}
    </li>
  )
}
