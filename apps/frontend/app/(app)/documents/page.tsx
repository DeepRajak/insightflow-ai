'use client'

import Link from 'next/link'
import { useState } from 'react'

import { ENOUGH_TO_FILTER, ListTools, NoMatch } from '@/components/brief/list-tools'
import { CheckForm } from '@/components/documents/check-form'
import { MarkedExample } from '@/components/documents/marked-example'
import { Counts } from '@/components/documents/status'
import { LoadError } from '@/components/shared/load-error'
import { PageHead } from '@/components/shared/page-head'
import { WakingNotice } from '@/components/shared/waking'
import { useDatasets } from '@/hooks/use-datasets'
import { useDocuments } from '@/hooks/use-documents'
import type { DocumentSummary } from '@/lib/api'
import { cn, relativeTime } from '@/lib/utils'

export default function DocumentsPage() {
  const { data, isLoading, isError, refetch } = useDocuments()
  const { data: datasets } = useDatasets()
  const names = new Map(datasets?.map((d) => [d.id, d.name]))
  const first = data?.length === 0

  return (
    <div>
      <PageHead title="Check a report before you send it">
        The figures in it are worked out again from your data. You see which ones hold, which do not, and the query behind each.
      </PageHead>

      <div className={cn('pt-10', first && 'grid items-start gap-x-12 gap-y-10 lg:grid-cols-12')}>
        <div className={cn(first && 'min-w-0 lg:col-span-7')}><CheckForm /></div>
        {first && <MarkedExample className="min-w-0 lg:col-span-5" />}
      </div>

      {!first && (
        <section className="min-h-60 pt-16">
          <h2 className="heading-display text-3xl">Checked before</h2>
          {isLoading ? (
            <div className="mt-5 border-t border-ink" aria-busy="true" aria-label="Loading your checks">
              {[0, 1].map((i) => (
                <div key={i} className="border-b border-ink/20 py-5">
                  <div className="h-7 w-full max-w-xl animate-pulse bg-ink/10 motion-reduce:animate-none" />
                  <div className="mt-2 h-4 w-44 animate-pulse bg-ink/10 motion-reduce:animate-none" />
                </div>
              ))}
              <WakingNotice pending className="mt-5" />
            </div>
          ) : isError && !data ? (
            <div className="mt-6"><LoadError what="your earlier checks" onRetry={() => refetch()} /></div>
          ) : data?.length ? (
            <List items={data} names={names} />
          ) : null}
        </section>
      )}
    </div>
  )
}

function List({ items, names }: { items: DocumentSummary[]; names: Map<string, string> }) {
  const [search, setSearch] = useState('')
  const wanted = search.trim().toLowerCase()
  const people = new Set(items.map((d) => d.started_by).filter(Boolean))
  const shown = items.filter((d) => `${d.title} ${names.get(d.dataset_id) ?? ''} ${d.started_by ?? ''}`.toLowerCase().includes(wanted))
  return (
    <>
      {items.length >= ENOUGH_TO_FILTER && (
        <div className="mt-5">
          <ListTools search={search} onSearch={setSearch} hint="A title or a dataset" shown={shown.length} total={items.length} />
        </div>
      )}
      {!shown.length && <NoMatch onClear={() => setSearch('')} />}
      <ul className="mt-5 border-t border-ink">
        {shown.map((d) => (
          <li key={d.id} className="border-b border-ink/20">
            <Link
              href={`/documents/${d.id}`}
              className="group grid gap-x-8 gap-y-2 py-5 focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink md:grid-cols-[1fr_auto] md:items-baseline"
            >
              <span className="min-w-0">
                <span className="heading-display line-clamp-2 break-words text-2xl decoration-1 underline-offset-4 group-hover:underline">{d.title}</span>
                <span className="mt-1 block text-sm text-ink-mute">
                  {[names.get(d.dataset_id), relativeTime(d.created_at), people.size > 1 && d.started_by].filter(Boolean).join(', ')}
                </span>
              </span>
              <span className="text-sm">
                {d.status === 'failed' ? (
                  <span className="font-medium">Did not finish</span>
                ) : d.status === 'running' ? (
                  <span className="text-ink-mute">Working</span>
                ) : (
                  d.counts && <Counts counts={d.counts} />
                )}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </>
  )
}
