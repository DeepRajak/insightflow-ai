'use client'

import { useQueryClient } from '@tanstack/react-query'
import { Check, Loader2, Plus, TriangleAlert, X } from 'lucide-react'
import dynamic from 'next/dynamic'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { useEffect, useRef, useState, type ReactNode } from 'react'

import { askAbout, count, fullDate, sourceOf } from '@/components/datasets/facts'
import { Tilt } from '@/components/motion'
import { action } from '@/components/shared/action'
import { LoadError } from '@/components/shared/load-error'
import { PageHead } from '@/components/shared/page-head'
import { WakingNotice } from '@/components/shared/waking'
import { isReading, isSlow, useAddSample, useDatasets } from '@/hooks/use-datasets'
import { useWorkspace } from '@/hooks/use-workspace'
import type { DatasetListItem } from '@/lib/api'
import { cn, relativeTime } from '@/lib/utils'

// The forms and their dialogs, only once someone is about to add data.
const Hold = ({ height }: { height: string }) => (
  <div className={cn('animate-pulse bg-ink/5 motion-reduce:animate-none', height)} aria-hidden />
)
const ConnectorSelector = dynamic(() => import('@/components/upload').then((m) => m.ConnectorSelector), {
  loading: () => <Hold height="h-[36rem] lg:h-[17.5rem]" />,
})
const Dropzone = dynamic(() => import('@/components/upload').then((m) => m.Dropzone), {
  loading: () => <Hold height="h-[16rem]" />,
})
const Sources = dynamic(() => import('@/components/upload').then((m) => m.Sources), {
  loading: () => <Hold height="h-[14.5rem] md:h-[4.25rem]" />,
})

const inTrouble = (d: DatasetListItem) => !isReading(d) && Boolean(d.eda_status === 'failed' || d.source_error)

const FILTERS: Array<{ id: string; name: string; fits: (d: DatasetListItem) => boolean }> = [
  { id: 'all', name: 'All', fits: () => true },
  { id: 'ready', name: 'Ready', fits: (d) => !isReading(d) && !inTrouble(d) },
  { id: 'reading', name: 'Reading now', fits: isReading },
  { id: 'trouble', name: 'Needs a look', fits: inTrouble },
]

export default function DatasetsPage() {
  const qc = useQueryClient()
  const router = useRouter()
  const { data: datasets, dataUpdatedAt, isError, refetch } = useDatasets()
  const { canEdit, role } = useWorkspace()
  /** Null until it is first opened. After that the forms stay mounted, so closing them does not lose an upload. */
  const [adding, setAdding] = useState<boolean | null>(null)
  const [wanted, setWanted] = useState('all')
  const mayEdit = canEdit || role === null
  const some = Boolean(datasets?.length)
  // One dataset leaves the page nearly blank, and the next thing to do is to add another.
  const single = datasets?.length === 1 && mayEdit

  // Other pages link here with ?add=1. With a single dataset the forms are on the page already.
  useEffect(() => {
    if (!some || !new URLSearchParams(window.location.search).has('add')) return
    setAdding(true)
    if (single) document.getElementById('add-data')?.scrollIntoView()
  }, [some, single])

  const here = useRef(true)
  useEffect(() => {
    here.current = true
    return () => {
      here.current = false
    }
  }, [])

  // The Brief is where the first findings turn up, and it shows the load while it runs.
  // Someone who has already gone to another page stays there.
  function added() {
    for (const key of ['datasets', 'brief']) qc.invalidateQueries({ queryKey: [key] })
    if (here.current) router.push('/dashboard')
  }

  return (
    <div className="space-y-8">
      <PageHead
        title="Datasets"
        actions={some && mayEdit && !single && (
          <button
            type="button" onClick={() => setAdding(!adding)} aria-expanded={Boolean(adding)} aria-controls="add-data"
            className={action(adding ? 'secondary' : 'primary', 'min-w-[7.5rem]')}
          >
            {adding ? <X className="h-4 w-4" aria-hidden /> : <Plus className="h-4 w-4" aria-hidden />}
            {adding ? 'Close' : 'Add data'}
          </button>
        )}
      >
        The files and sources your answers come from.
      </PageHead>

      {some && mayEdit && !single && (
        <section id="add-data" aria-label="Add data" hidden={!adding} className="border border-ink bg-paper-soft p-5 sm:p-7">
          <h2 className="sr-only">Add data</h2>
          {adding !== null && <ConnectorSelector onCreated={added} />}
        </section>
      )}

      {!datasets ? (
        isError ? <LoadError what="your datasets" onRetry={() => refetch()} /> : <ListSkeleton />
      ) : some ? (
        <List datasets={datasets} asOf={dataUpdatedAt} wanted={wanted} onWant={setWanted} />
      ) : mayEdit ? (
        <FirstData onAdded={added} />
      ) : (
        <div className="max-w-xl">
          <h2 className="heading-display text-3xl">There is no data here yet</h2>
          <p className="mt-2 text-lg leading-relaxed text-ink-mute">An editor or admin of this workspace can add some.</p>
        </div>
      )}

      {single && (
        <section id="add-data" aria-labelledby="add-more" className="scroll-mt-24 pt-8">
          <h2 id="add-more" className="heading-display text-3xl">{datasets[0].is_sample ? 'Now try it with your own data' : 'Add more data'}</h2>
          <p className="mb-6 mt-2 max-w-xl leading-relaxed text-ink-mute">
            {datasets[0].is_sample
              ? 'A file with one row per sale, order or event is enough. The first findings take about a minute.'
              : 'Each file or table is a dataset of its own, with its own findings, goals and questions.'}
          </p>
          <ConnectorSelector onCreated={added} />
        </section>
      )}
    </div>
  )
}

function List({ datasets, asOf, wanted, onWant }: {
  datasets: DatasetListItem[]; asOf: number; wanted: string; onWant: (filter: string) => void
}) {
  const worthSorting = datasets.length >= 6 || (datasets.length > 1 && datasets.some(inTrouble))
  const filter = (worthSorting && FILTERS.find((f) => f.id === wanted)) || FILTERS[0]
  const shown = datasets.filter(filter.fits)
  return (
    <div>
      {worthSorting && (
        <div role="group" aria-label="Which datasets to show" className="-ml-3 mb-2 flex flex-wrap gap-x-1">
          {FILTERS.map((f) => (
            <button
              key={f.id} type="button" onClick={() => onWant(f.id)} aria-pressed={f === filter}
              className={cn(
                'min-h-10 border-b-2 px-3 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink',
                f === filter ? 'border-ink font-medium text-ink' : 'border-transparent text-ink-mute hover:text-ink',
              )}
            >
              {f.name} <span className="tabular ml-1 text-ink-mute">{datasets.filter(f.fits).length}</span>
            </button>
          ))}
        </div>
      )}
      {shown.length ? (
        <ul className={cn(worthSorting && 'border-t border-ink/20')}>
          {shown.map((d) => <Row key={d.id} dataset={d} slow={isSlow(d, asOf)} />)}
        </ul>
      ) : (
        <p className="border-t border-ink/20 py-8 text-ink-mute">None right now.</p>
      )}
    </div>
  )
}

function Row({ dataset: d, slow }: { dataset: DatasetListItem; slow: boolean }) {
  const { icon: Icon, name: kind } = sourceOf(d)
  return (
    <li className="relative border-b border-ink/20 py-6">
      <div className="grid items-start gap-x-8 gap-y-4 md:grid-cols-[minmax(0,1fr)_23rem] lg:grid-cols-[minmax(0,1fr)_25rem_auto]">
        <div>
          <h2 className="heading-display break-words text-2xl">
            {/* The whole row opens it. */}
            <Link
              href={`/datasets/${d.id}`}
              className="after:absolute after:inset-0 hover:underline hover:decoration-2 hover:underline-offset-4 focus-visible:outline-none focus-visible:after:outline focus-visible:after:outline-2 focus-visible:after:outline-ink"
            >
              {d.name}
            </Link>
          </h2>
          <p className="mt-1.5 flex flex-wrap items-center gap-x-5 gap-y-1 text-sm text-ink-mute">
            <span className="inline-flex items-center gap-2"><Icon className="h-4 w-4" aria-hidden /> {kind}</span>
            <State dataset={d} slow={slow} />
          </p>
        </div>
        <dl className="grid grid-cols-3 gap-x-4 text-sm">
          <Fact name="Rows">{d.row_count?.toLocaleString('en-US') ?? 'Not yet'}</Fact>
          <Fact name="Newest date">{d.newest_date ? fullDate(d.newest_date) : d.last_refreshed ? 'No dates' : 'Not yet'}</Fact>
          <Fact name="Last load">{d.last_refreshed ? relativeTime(d.last_refreshed) : 'Not yet'}</Fact>
        </dl>
        {/* Above the link that covers the row. Its place is held, so the facts stay in line. */}
        <div className="relative z-10 w-fit empty:hidden lg:w-28 lg:text-right lg:empty:block">
          {d.eda_status === 'done' && (
            <Link href={askAbout(d.id)} aria-label={`Ask a question about ${d.name}`} className={action('small')}>Ask</Link>
          )}
        </div>
      </div>
      <Latest dataset={d} />
    </li>
  )
}

function Fact({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-ink-mute">{name}</dt>
      <dd className="tabular mt-0.5 font-medium">{children}</dd>
    </div>
  )
}

function State({ dataset: d, slow }: { dataset: DatasetListItem; slow: boolean }) {
  const look = 'inline-flex items-center gap-2'
  if (isReading(d)) {
    return (
      <span className={cn(look, 'text-ink')}>
        <Loader2 className="h-4 w-4 animate-spin motion-reduce:animate-none" aria-hidden />
        {slow ? 'Taking longer than it should' : 'Reading now'}
      </span>
    )
  }
  if (inTrouble(d)) {
    return (
      <span className={cn(look, 'font-medium text-ink')}>
        <TriangleAlert className="h-4 w-4" aria-hidden />
        {d.source_error ? 'Source not answering' : d.last_refreshed ? 'Last load did not finish' : 'Could not be read'}
      </span>
    )
  }
  return <span className={look}><Check className="h-4 w-4 text-forest" aria-hidden /> Ready</span>
}

/** What the last load brought, or why it brought nothing. */
function Latest({ dataset: d }: { dataset: DatasetListItem }) {
  if (isReading(d)) return null
  if (d.source_error) return <p className="mt-3 max-w-3xl leading-relaxed">{d.source_error}</p>
  if (d.eda_status === 'failed') return <p className="mt-3 max-w-3xl leading-relaxed">Open it to see why and to try again.</p>
  if (!d.changed) return <p className="mt-3 text-ink-mute">Nothing to report from the last load.</p>
  const { severity, text, more } = d.changed
  return (
    <p className="mt-3 flex max-w-3xl gap-3 leading-relaxed">
      {severity !== 'info' && <TriangleAlert className="mt-1 h-4 w-4 shrink-0 text-vermillion" aria-label="Worth checking" />}
      <span className={severity === 'info' ? 'text-ink-mute' : undefined}>
        {text}{more > 0 && <span className="text-ink-mute"> And {count(more, 'other change')}.</span>}
      </span>
    </p>
  )
}

/** A new account: a shop to look around in, or their own data. */
function FirstData({ onAdded }: { onAdded: () => void }) {
  const sample = useAddSample()
  return (
    <div className="space-y-8">
      <div className="grid gap-8 lg:grid-cols-2">
        <Tilt max={4}>
          <section aria-labelledby="look-around" className="flex h-full flex-col items-start border border-ink bg-paper-card p-5 shadow-[8px_8px_0_#0A0A0A] sm:p-8">
            <h2 id="look-around" className="heading-display text-3xl">Look around first</h2>
            <p className="mb-5 mt-2 max-w-md leading-relaxed text-ink-mute">
              A made-up shop with a few surprises in its orders. You can ask it anything, and delete it whenever you like.
            </p>
            <button type="button" onClick={() => sample.mutate(undefined, { onSuccess: onAdded })} disabled={sample.isPending} className={action('primary', 'mt-auto')}>
              {sample.isPending ? 'Adding the shop…' : 'Try a sample shop'}
            </button>
          </section>
        </Tilt>
        <section aria-label="Use your own file">
          <Dropzone onUploaded={onAdded} quiet className="h-full" />
        </section>
      </div>
      <section aria-labelledby="connect">
        <h2 id="connect" className="heading-display mb-4 text-2xl">Or connect a source that is read again every day</h2>
        <Sources onCreated={onAdded} className="md:grid-cols-3" />
      </section>
    </div>
  )
}

/** Two rows of the real height, so the page stays put when the list arrives. */
function ListSkeleton() {
  const bar = 'animate-pulse bg-ink/10 motion-reduce:animate-none'
  return (
    <div className="min-h-[60vh]">
      <span className="sr-only" role="status">Loading your datasets</span>
      <ul aria-hidden>
        {[0, 1].map((i) => (
          <li key={i} className="h-[14.75rem] border-b border-ink/20 py-6 md:h-[9.25rem]">
            <div className={`h-7 w-56 max-w-full ${bar}`} />
            <div className={`mt-3 h-4 w-40 ${bar}`} />
            <div className={`mt-5 h-4 w-2/3 ${bar}`} />
          </li>
        ))}
      </ul>
      <WakingNotice pending className="mt-6" />
    </div>
  )
}
