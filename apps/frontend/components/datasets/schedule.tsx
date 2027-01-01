'use client'

import Link from 'next/link'

import { useSetCadence } from '@/hooks/use-datasets'
import type { Cadence, DatasetDetail } from '@/lib/api'
import { sourceOf } from './facts'

const EVERY: Record<Cadence, string> = {
  hourly: 'once an hour', daily: 'once a day', weekly: 'once a week', manual: 'only when I ask',
}

/** The server sleeps while nobody visits, and a source is read again once it is awake. */
const WHEN = 'the next time the site is in use'

/** When the data is looked at again, and what makes it change. */
export function Schedule({ data, canEdit }: { data: DatasetDetail; canEdit: boolean }) {
  const save = useSetCadence(data.id)
  if (data.is_sample) {
    return (
      <p className="max-w-xl text-sm leading-relaxed text-ink-mute">
        This is a made-up shop, so look around and try anything.{' '}
        {canEdit && <Link href="/datasets?add=1" className="link font-medium text-ink">Add your own data</Link>}
      </p>
    )
  }
  if (!sourceOf(data).connected) {
    return (
      <p className="max-w-xl text-sm leading-relaxed text-ink-mute">
        This is a file, so it changes when you upload a newer one. Your rules, goals and history stay.
      </p>
    )
  }
  const now = (save.isPending ? save.variables : (data.refresh_cadence as Cadence | null)) ?? 'manual'
  if (!canEdit) {
    return <p className="text-sm text-ink-mute">Checked {now === 'manual' ? 'only when someone asks' : `${EVERY[now]}, ${WHEN}`}.</p>
  }
  return (
    <label className="flex flex-wrap items-center gap-2 text-sm text-ink-mute">
      Checked
      <select
        value={now}
        disabled={save.isPending}
        onChange={(e) => save.mutate(e.target.value as Cadence)}
        className="min-h-10 border border-ink/50 bg-paper-card px-2 font-medium text-ink focus:outline focus:outline-2 focus:outline-offset-2 focus:outline-ink"
      >
        {Object.entries(EVERY).map(([value, text]) => <option key={value} value={value}>{text}</option>)}
      </select>
      {now !== 'manual' && WHEN}
    </label>
  )
}
