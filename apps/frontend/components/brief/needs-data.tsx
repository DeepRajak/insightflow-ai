'use client'

import Link from 'next/link'

import { action } from '@/components/shared/action'
import { isReading, useAddSample, useDatasets } from '@/hooks/use-datasets'
import { useWorkspace } from '@/hooks/use-workspace'

/** For anything that cannot start without a dataset: says so, and offers the two ways to get one. */
export function NeedsData({ className }: { className?: string }) {
  const { data = [] } = useDatasets()
  const { canEdit, current } = useWorkspace()
  const sample = useAddSample()
  const reading = data.find(isReading)

  if (reading) {
    return (
      <div className={className} role="status">
        <p className="font-medium">{reading.name} is still being read.</p>
        <p className="mt-1 text-ink-mute">This usually takes less than a minute. You can carry on here once it is done.</p>
      </div>
    )
  }
  if (data.length) {
    return (
      <div className={className}>
        <p className="font-medium">None of your datasets could be read.</p>
        <Link href="/datasets" className={action('secondary', 'mt-4')}>See what went wrong</Link>
      </div>
    )
  }
  return (
    <div className={className}>
      <p className="font-medium">This needs some data first.</p>
      {current && !canEdit ? (
        <p className="mt-1 text-ink-mute">You can read here but not add data. Ask an editor or admin of {current.name}.</p>
      ) : (
        <div className="mt-4 flex flex-wrap items-center gap-3">
          <button type="button" onClick={() => sample.mutate()} disabled={sample.isPending || sample.isSuccess} className={action('primary')}>
            {sample.isPending ? 'Adding…' : 'Try a sample shop'}
          </button>
          <Link href="/datasets?add=1" className={action('secondary')}>Add your data</Link>
        </div>
      )}
    </div>
  )
}
