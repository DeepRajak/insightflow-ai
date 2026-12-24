import Link from 'next/link'

import { action } from '@/components/shared/action'
import type { Turn } from './types'

/** A question that got no answer. It stays where it was asked, with every way on from here. */
export function FailedQuestion({ turn, datasetId, busy, onAgain, onEdit }: {
  turn: Turn
  datasetId: string
  busy: boolean
  onAgain: () => void
  onEdit: () => void
}) {
  const stopped = turn.state === 'stopped'
  return (
    <div className={stopped ? 'border-l-2 border-ink/40 pl-5' : 'border-l-2 border-ink pl-5'}>
      <p className="max-w-2xl break-words leading-relaxed">{stopped ? 'You stopped this before it was answered.' : turn.problem}</p>
      <div className="mt-4 flex flex-wrap items-center gap-x-5 gap-y-2">
        <button type="button" onClick={onAgain} disabled={busy} className={action('secondary')}>Try again</button>
        <button type="button" onClick={onEdit} className={action('quiet', 'min-h-10')}>Edit the question</button>
        {!stopped && <Link href={`/datasets/${datasetId}/sql`} className={action('quiet', 'min-h-10')}>Write SQL instead</Link>}
      </div>
    </div>
  )
}
