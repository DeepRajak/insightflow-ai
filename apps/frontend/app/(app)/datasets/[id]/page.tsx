'use client'

import Link from 'next/link'
import { use, useEffect, type ReactNode } from 'react'

import { Answers } from '@/components/datasets/answers'
import { Changes } from '@/components/datasets/changes'
import { hasFigures } from '@/components/datasets/facts'
import { Figures } from '@/components/datasets/figures'
import { DatasetHeader } from '@/components/datasets/header'
import { Manage } from '@/components/datasets/manage'
import { Rows } from '@/components/datasets/rows'
import { reveal } from '@/components/datasets/section'
import { FirstLoad, LoadFailed, SourceStopped, TakingLong } from '@/components/datasets/state'
import { UsedIn } from '@/components/datasets/uses'
import { action } from '@/components/shared/action'
import { LoadError } from '@/components/shared/load-error'
import { WakingNotice } from '@/components/shared/waking'
import { isReading, isSlow, useDataset, useDatasetChanges } from '@/hooks/use-datasets'
import { useWorkspace } from '@/hooks/use-workspace'
import { ApiError, type DatasetDetail } from '@/lib/api'

export default function DatasetDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const { data, error, dataUpdatedAt, refetch } = useDataset(id)
  // Asked for at the same time, and waited for, because it is near the top of the page.
  const changes = useDatasetChanges(id)
  const { canEdit, role } = useWorkspace()

  const name = data?.name
  useEffect(() => {
    if (name) document.title = `${name} | InsightFlow`
  }, [name])

  // Links such as #changes and #privacy point at parts that were not there, or are closed, when the browser looked for them.
  const shown = Boolean(data) && !changes.isLoading
  useEffect(() => {
    if (!shown) return
    const go = () => window.location.hash && reveal(window.location.hash.slice(1))
    go()
    window.addEventListener('hashchange', go)
    return () => window.removeEventListener('hashchange', go)
  }, [shown])

  if (!data) {
    if (!error) return <DatasetSkeleton />
    if (error instanceof ApiError && error.status === 404) return <NotHere />
    return <LoadError what="this dataset" onRetry={() => refetch()} />
  }
  if (!shown) return <DatasetSkeleton />

  // Until the role is known, hold the place of what an editor sees, so the page does not jump.
  const mayEdit = canEdit || role === null
  const reading = isReading(data)
  const trouble =
    isSlow(data, dataUpdatedAt) ? <TakingLong data={data} canEdit={mayEdit} />
    : data.eda_status === 'failed' ? <LoadFailed data={data} canEdit={mayEdit} />
    : data.source_error && !reading ? <SourceStopped data={data} canEdit={mayEdit} />
    : null

  return (
    <div className="space-y-14">
      <DatasetHeader data={data} canEdit={mayEdit} />
      {hasFigures(data)
        ? <Loaded data={data} canEdit={mayEdit} reading={reading} trouble={trouble} />
        : trouble ?? <FirstLoad data={data} />}
      {mayEdit && (hasFigures(data) || trouble) && <Manage data={data} />}
    </div>
  )
}

/** Everything known about data that has been loaded at least once. */
function Loaded({ data, canEdit, reading, trouble }: {
  data: DatasetDetail; canEdit: boolean; reading: boolean; trouble: ReactNode
}) {
  return (
    <>
      {trouble}
      <Figures data={data} />
      <Changes id={data.id} metrics={data.metrics} canEdit={canEdit} reading={reading} />
      <Answers data={data} canEdit={canEdit} reading={reading} />
      <Rows id={data.id} name={data.name} total={data.row_count ?? 0} status={data.eda_status} />
      <UsedIn id={data.id} />
    </>
  )
}

function NotHere() {
  return (
    <div className="max-w-xl py-6">
      <h1 className="heading-display text-4xl">This dataset is not here</h1>
      <p className="mt-3 text-lg leading-relaxed text-ink-mute">It was deleted, or it belongs to another workspace.</p>
      <Link href="/datasets" className={action('primary', 'mt-6')}>See your datasets</Link>
    </div>
  )
}

/** The shape of the page above, so nothing moves when it arrives. */
function DatasetSkeleton() {
  const bar = 'animate-pulse bg-ink/10 motion-reduce:animate-none'
  return (
    <div className="min-h-screen">
      <span className="sr-only" role="status">Loading the dataset</span>
      <div className="border-b border-ink pb-8">
        <div className={`mt-3 h-4 w-24 ${bar}`} />
        <div className="mt-5 flex flex-wrap items-end justify-between gap-x-10 gap-y-5">
          <div className="w-full max-w-xl">
            <div className={`h-12 w-3/4 sm:h-14 ${bar}`} />
            <div className={`mt-5 h-6 w-full ${bar}`} />
          </div>
          <div className="flex flex-wrap gap-3">
            <div className={`h-[2.625rem] w-40 ${bar}`} />
            <div className={`h-[2.625rem] w-48 ${bar}`} />
          </div>
        </div>
      </div>
      <div className="mt-5 min-h-10"><WakingNotice pending /></div>
      <div className={`mt-14 h-8 w-48 ${bar}`} />
      <div className="mt-6 grid gap-x-14 gap-y-10 lg:grid-cols-12">
        <div className={`h-64 lg:col-span-7 ${bar}`} />
        <div className={`h-64 lg:col-span-5 ${bar}`} />
      </div>
      <div className={`mt-14 h-8 w-64 ${bar}`} />
      <div className={`mt-6 h-56 ${bar}`} />
    </div>
  )
}
