'use client'

import { useQuery } from '@tanstack/react-query'
import Link from 'next/link'
import { use, useMemo } from 'react'

import { Board, BoardHolder } from '@/components/dashboard/board'
import { dataDate, longDay, oldestDate } from '@/components/dashboard/dates'
import { contentOf, isBlankNote, readWidgets } from '@/components/dashboard/types'
import { useTitle } from '@/components/dashboard/use-title'
import { Plain } from '@/components/landing/plain-page'
import { action } from '@/components/shared/action'
import { WakingNotice } from '@/components/shared/waking'
import { api, ApiError, type PublicDashboard } from '@/lib/api'

export default function PublicDashboardPage({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = use(params)
  const { data, error, refetch } = useQuery({
    queryKey: ['public-dashboard', slug],
    queryFn: () => api.publicDashboards.get(slug),
  })
  useTitle(data?.name)

  if (!data && error instanceof ApiError && error.status === 404) {
    return (
      <Plain title="This link has been closed." text="It reached its end date, or whoever sent it stopped sharing. Ask them for a new one. If you copied the address by hand, check that all of it is there.">
        <Link href="/example" className={action('primary')}>See an example</Link>
        <Link href="/" className={action('secondary')}>What is InsightFlow?</Link>
      </Plain>
    )
  }
  return (
    <div className="flex min-h-screen flex-col bg-background">
      <header className="sticky top-0 z-30 border-b-2 border-ink bg-background/95 backdrop-blur">
        <div className="container flex h-16 items-center justify-between gap-6">
          <Link href="/" className="heading-display text-2xl focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink sm:text-3xl">InsightFlow</Link>
          <span className="text-right text-sm text-ink-mute">Shared with you, read only</span>
        </div>
      </header>
      <main className="container flex-1 py-8 md:py-12">
        {data ? <Shared page={data} /> : error ? <Problem error={error} onRetry={() => refetch()} /> : <Loading />}
      </main>
      <footer className="border-t border-ink/20">
        <div className="container flex flex-wrap items-center justify-between gap-x-10 gap-y-2 py-6 text-sm text-ink-mute">
          <p className="max-w-2xl">
            Made with InsightFlow, which finds what changed in your data and shows the query behind every figure.{' '}
            <Link href="/" className="link whitespace-nowrap text-ink">See how it works</Link>
          </p>
          {data?.expires_at && <p>This link works until {longDay(data.expires_at)}.</p>}
        </div>
      </footer>
    </div>
  )
}

function Shared({ page }: { page: PublicDashboard }) {
  const content = useMemo(() => {
    const found = contentOf(page)
    return { ...found, asOf: page.as_of ?? oldestDate(found) }
  }, [page])
  const widgets = useMemo(() => readWidgets(page.widgets), [page])
  const { asOf } = content
  return (
    <>
      <header className="border-b border-ink pb-8">
        <h1 className="heading-display max-w-5xl break-words text-5xl sm:text-6xl lg:text-7xl">{page.name}</h1>
        {asOf && <p className="mt-5 text-lg text-ink-mute">{dataDate(asOf, true)}</p>}
      </header>
      <div className="mt-8">
        {widgets.every(isBlankNote) ? (
          <p className="py-10 text-lg text-ink-mute">Nothing has been put on this dashboard yet.</p>
        ) : (
          <Board widgets={widgets} content={content} lift />
        )}
      </div>
    </>
  )
}

function Loading() {
  return (
    <>
      <div className="border-b border-ink pb-8">
        <div className="h-16 max-w-xl animate-pulse bg-ink/10 lg:h-[4.75rem]" />
        <div className="mt-5 h-7"><WakingNotice pending /></div>
      </div>
      <div className="mt-8"><BoardHolder /></div>
    </>
  )
}

function Problem({ error, onRetry }: { error: Error; onRetry: () => void }) {
  const busy = error instanceof ApiError && error.status === 429
  return (
    <div role="alert" className="max-w-xl py-10">
      <h1 className="heading-display text-5xl">This dashboard did not load</h1>
      <p className="mt-4 text-lg leading-relaxed text-ink-mute">
        {busy
          ? 'Too many people opened it in the last minute. Wait a moment, then try again.'
          : 'The server did not answer. It may be waking up, which can take a minute.'}
      </p>
      <button type="button" onClick={onRetry} className={action('secondary', 'mt-6')}>Try again</button>
    </div>
  )
}
