'use client'

import { useFoundPrivate } from '@/hooks/use-datasets'
import { cn } from '@/lib/utils'
import { named, plainName } from './facts'
import { reveal } from './section'

/** Says once, before anyone asks, which columns the AI does not get to see. Nothing when there are none. */
export function KeptLine({ id, here = false, className }: {
  id: string
  /** The list is on this very page. */
  here?: boolean
  className?: string
}) {
  const kept = useFoundPrivate(id)
  if (!kept.length) return null
  return (
    <p className={cn('leading-relaxed text-ink-mute', className)}>
      <span className="text-ink">{named(kept.map(plainName))}</span> {kept.length === 1 ? 'looks' : 'look'} private, so the AI never
      sees what is in {kept.length === 1 ? 'it' : 'them'}.{' '}
      <a
        href={here ? '#privacy' : `/datasets/${id}#privacy`}
        onClick={here ? (e) => { e.preventDefault(); reveal('privacy') } : undefined}
        className="link whitespace-nowrap font-medium text-ink"
      >
        Check the list
      </a>
    </p>
  )
}
