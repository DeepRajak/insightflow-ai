'use client'

import { useQuery } from '@tanstack/react-query'
import Link from 'next/link'
import { use } from 'react'

import { WriteUp } from '@/components/investigation/write-up'
import { ActionLink } from '@/components/landing/action-link'
import { Plain } from '@/components/landing/plain-page'
import { action } from '@/components/shared/action'
import { WakingNotice } from '@/components/shared/waking'
import { api, ApiError, type SharedInvestigation } from '@/lib/api'
import { cn, parseTime, shortDate } from '@/lib/utils'

const longDate = (day: Date) =>
  day.toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric' })

export default function SharedInvestigationPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = use(params)
  const { data, error, isFetching, refetch } = useQuery({
    queryKey: ['shared', slug],
    queryFn: () => api.investigations.shared(slug),
    staleTime: Infinity, // every request counts as a view
  })
  if (!data && error instanceof ApiError && error.status === 404) return <Closed />
  return (
    <div className="flex min-h-screen flex-col bg-background">
      <header className="sticky top-0 z-30 border-b-2 border-ink bg-background/95 backdrop-blur">
        <div className="container flex h-16 items-center justify-between gap-6">
          <Link href="/" className="heading-display text-2xl sm:text-3xl">InsightFlow</Link>
          <span className="text-right text-sm text-ink-mute">Shared with you, read only</span>
        </div>
      </header>
      <main className="container min-h-[80vh] flex-1 py-8 md:py-12">
        {data ? (
          <Shared item={data} />
        ) : error ? (
          <NotLoaded busy={isFetching} onRetry={() => refetch()} />
        ) : (
          <Loading />
        )}
      </main>
    </div>
  )
}

function Shared({ item }: { item: SharedInvestigation }) {
  const { result } = item
  // The last period that has a figure says how fresh the data was, whoever is reading and whenever.
  const last = result.series.filter((p) => p.value != null).at(-1)
  const grain = result.scope.grain
  const reaches = last && `${grain === 'week' ? 'the week of ' : ''}${shortDate(last.period, grain)}${grain === 'month' ? '' : ` ${last.period.slice(0, 4)}`}`
  return (
    <WriteUp
      result={result}
      byline={
        <>
          <p>
            From {item.dataset_name}
            {item.completed_at && `, worked out on ${longDate(parseTime(item.completed_at))}`}
            {item.data_loaded_at
              ? ` from data loaded on ${longDate(parseTime(item.data_loaded_at))}`
              : reaches && ` from data that reaches ${reaches}`}
          </p>
          <p className="mt-1">
            InsightFlow wrote this from the data itself: it looked for what changed, then tried to prove that wrong.
          </p>
        </>
      }
      receipts={
        item.include_receipts
          ? 'The queries this page rests on, each with its result.'
          : 'The result behind each figure. Whoever shared this left the queries out.'
      }
    >
      <footer className="flex flex-wrap items-center justify-between gap-x-10 gap-y-5 border-t border-ink pt-8">
        <p className="max-w-md leading-relaxed text-ink-mute">
          InsightFlow watches a dataset and writes a page like this when something changes. It is free to try.
        </p>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
          <Link href="/register" className={action('primary')}>Try it on your own file</Link>
          <Link href="/example" className={action('quiet')}>Read an example first</Link>
        </div>
      </footer>
    </WriteUp>
  )
}

function Closed() {
  return (
    <Plain
      title="This link has been closed."
      text="It reached its end date, or the person who sent it stopped sharing. Ask them for a new one. If you copied the address by hand, check that all of it is there."
    >
      <ActionLink href="/example">See an example</ActionLink>
      <ActionLink href="/" tone="outline">What is InsightFlow?</ActionLink>
    </Plain>
  )
}

function NotLoaded({ busy, onRetry }: { busy: boolean; onRetry: () => void }) {
  return (
    <div role="alert" className="max-w-xl py-10">
      <h1 className="heading-display text-4xl sm:text-5xl">This did not load</h1>
      <p className="mt-4 text-lg leading-relaxed text-ink-mute">
        The link is probably fine. The server did not answer, and it can take a minute to wake up.
      </p>
      <button type="button" onClick={onRetry} disabled={busy} className={action('primary', 'mt-8')}>
        {busy ? 'Trying…' : 'Try again'}
      </button>
    </div>
  )
}

function Loading() {
  const bar = 'animate-pulse bg-ink/10 motion-reduce:animate-none'
  return (
    <div className="border-b border-ink pb-10" aria-busy="true">
      <h1 className="sr-only">Loading the investigation</h1>
      <p className="text-sm text-ink-mute">Opening the investigation that was shared with you</p>
      <div className="mt-10 grid items-end gap-x-10 gap-y-8 lg:grid-cols-12">
        <div className="lg:col-span-7">
          <div className={cn(bar, 'h-10 w-full sm:h-12 xl:h-14')} />
          <div className={cn(bar, 'mt-3 h-10 w-4/5 sm:h-12 xl:h-14')} />
          <div className={cn(bar, 'mt-8 h-14 w-64')} />
          <WakingNotice pending className="mt-6" />
        </div>
        <div className={cn(bar, 'h-40 lg:col-span-5 lg:h-80')} />
      </div>
    </div>
  )
}
