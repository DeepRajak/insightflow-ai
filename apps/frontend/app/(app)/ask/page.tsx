'use client'

import Link from 'next/link'
import { useSearchParams } from 'next/navigation'
import { Suspense, useState } from 'react'

import { NeedsData } from '@/components/brief/needs-data'
import { ChatSkeleton, DatasetChat, ExampleAnswer, lastDataset } from '@/components/chat'
import { action } from '@/components/shared/action'
import { FIELD } from '@/components/shared/field'
import { LoadError } from '@/components/shared/load-error'
import { PageHead } from '@/components/shared/page-head'
import { isReading, useDataset, useDatasets } from '@/hooks/use-datasets'
import { ApiError } from '@/lib/api'
import { cn } from '@/lib/utils'

export default function AskPage() {
  return (
    <Suspense fallback={<div className="space-y-6"><Top /><ChatSkeleton /></div>}>
      <Ask />
    </Suspense>
  )
}

/** The dataset in the address. Changing it there keeps whatever else the address carries. */
function useNamed(): [string | null, (id: string) => void] {
  const query = useSearchParams()
  return [
    query.get('dataset') || null,
    (id) => {
      const next = new URLSearchParams(query)
      next.set('dataset', id)
      window.history.replaceState(null, '', `?${next}`)
    },
  ]
}

function Ask() {
  const { data, isError, refetch } = useDatasets()
  const [named, choose] = useNamed()
  // Read once: asking about other data in a second tab must not change what this one shows.
  const [last] = useState(lastDataset)

  // One that is being read or could not be read has its own words below, but only when it was asked for.
  const ready = data?.filter((d) => d.eda_status === 'done' || d.id === named || (d.id === last && isReading(d))) ?? []
  const usual = ready.find((d) => d.id === last) ?? ready.find((d) => !d.is_sample) ?? ready[0]
  const open = named ?? usual?.id ?? null

  // The list can be a little old, so the server is asked about the one in the address.
  const { data: found, error } = useDataset(named)
  const gone = !found && error instanceof ApiError && (error.status === 404 || error.status === 422)

  return (
    <div className="space-y-6">
      <Top>
        {ready.length > 0 && (
          <div className="grid w-full min-w-0 grid-cols-[minmax(0,1fr)_auto] items-center gap-x-5 gap-y-1.5 sm:w-auto sm:grid-cols-[18rem_auto]">
            <label htmlFor="ask-about" className="text-sm font-medium">Data to ask about</label>
            <select
              id="ask-about"
              value={ready.some((d) => d.id === open) ? open ?? '' : ''}
              onChange={(e) => choose(e.target.value)}
              className={cn(FIELD, 'col-span-2 row-start-2 mt-0 h-11 sm:col-span-1 sm:h-auto')}
            >
              {!ready.some((d) => d.id === open) && <option value="" disabled>Choose a dataset</option>}
              {ready.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
            </select>
            {open && !gone && <Link href={`/datasets/${open}/sql`} className={action('quiet', 'sm:row-start-2')}>Write SQL instead</Link>}
          </div>
        )}
      </Top>

      {gone ? (
        <div role="alert" className="max-w-lg py-4">
          <h2 className="heading-display text-3xl">This dataset is not here</h2>
          <p className="mt-2 leading-relaxed text-ink-mute">
            It was deleted, or it belongs to another workspace.{ready.length > 0 && ' You can choose other data above.'}
          </p>
          <Link href="/datasets" className={action('secondary', 'mt-5')}>See your datasets</Link>
        </div>
      ) : open ? (
        <DatasetChat id={open} />
      ) : data ? (
        <div className="grid gap-x-16 gap-y-12 py-4 lg:grid-cols-2 lg:py-8">
          <div>
            <h2 className="heading-display text-4xl">Ask your data anything</h2>
            <p className="mb-8 mt-3 max-w-md text-lg leading-relaxed text-ink-mute">
              Type a question in plain words. The AI writes the query, the database runs it, and you can read both.
            </p>
            <NeedsData />
          </div>
          <ExampleAnswer className="max-w-xl" />
        </div>
      ) : isError ? (
        <LoadError what="your datasets" onRetry={() => void refetch()} />
      ) : (
        <ChatSkeleton />
      )}
    </div>
  )
}

function Top({ children }: { children?: React.ReactNode }) {
  return (
    <PageHead title="Ask" className="pb-6" actions={children}>
      Every answer comes with the query behind it.
    </PageHead>
  )
}
