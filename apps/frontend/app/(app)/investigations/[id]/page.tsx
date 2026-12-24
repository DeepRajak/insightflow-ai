'use client'

import { Check } from 'lucide-react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { use, useState } from 'react'

import { PageProblem } from '@/components/brief/page-problem'
import { StillWorking } from '@/components/brief/still-working'
import { hasOutcome, Outcome } from '@/components/investigation/outcome'
import { PdfButton } from '@/components/investigation/pdf-button'
import { ShareDialog } from '@/components/investigation/share-dialog'
import { StartInvestigationDialog } from '@/components/investigation/start-dialog'
import { WriteUp } from '@/components/investigation/write-up'
import { action } from '@/components/shared/action'
import { DeleteDialog } from '@/components/shared/delete-dialog'
import { WakingNotice } from '@/components/shared/waking'
import { sameAgain, useDeleteInvestigation, useInvestigation, useStartInvestigation } from '@/hooks/use-investigations'
import { useWorkspace } from '@/hooks/use-workspace'
import { ApiError, type InvestigationDetail, type InvestigationResult } from '@/lib/api'
import { cn, relativeTime } from '@/lib/utils'

export default function InvestigationPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const { data, isLoading, error, isFetching, refetch } = useInvestigation(id)

  // Deleted, though a copy from before may still be in memory.
  const gone = error instanceof ApiError && error.status === 404
  if (!gone && data?.status === 'done' && data.result) return <Finished item={data} result={data.result} />
  if (!gone && data) return <Working item={data} checking={isFetching} onCheck={() => refetch()} />
  if (isLoading || !error) return <Skeleton />
  return (
    <PageProblem
      error={error}
      what="investigation"
      back={{ href: '/investigations', label: 'See all investigations' }}
      onRetry={() => refetch()}
    />
  )
}

/** The header of a finished one, in grey, so the headline lands where the bars were. */
function Skeleton() {
  const bar = 'animate-pulse bg-ink/10 motion-reduce:animate-none'
  return (
    <div className="border-b border-ink pb-10" aria-busy="true">
      <h1 className="sr-only">Loading the investigation</h1>
      <p className="flex min-h-10 items-center text-sm text-ink-mute">Opening the investigation</p>
      <div className="mt-4 grid items-end gap-x-10 gap-y-8 lg:grid-cols-12">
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

function Working({ item, checking, onCheck }: { item: InvestigationDetail; checking: boolean; onCheck: () => void }) {
  const start = useStartInvestigation()
  const failed = item.status === 'failed'
  const starting = start.isPending || start.isSuccess
  return (
    <div className="max-w-2xl py-6">
      <p className="text-sm text-ink-mute">
        <Link href="/investigations" className="link hover:text-ink">Investigations</Link>, from{' '}
        <Link href={`/datasets/${item.dataset_id}`} className="link hover:text-ink">{item.dataset_name}</Link>
      </p>
      <h1 className="heading-display mt-3 break-words text-4xl sm:text-5xl">{failed ? 'This one did not finish' : item.title}</h1>
      {failed && (
        <div role="alert" className="mt-6 border-l-2 border-ink pl-5">
          <p className="text-sm text-ink-mute">{item.title}</p>
          <p className="mt-1 text-lg leading-relaxed">{item.error || 'It stopped before it was done. Nothing was saved from it.'}</p>
          <div className="mt-5 flex flex-wrap items-center gap-x-6 gap-y-2">
            <button type="button" onClick={() => start.mutate(sameAgain(item))} disabled={starting} className={action('primary')}>
              {starting ? 'Starting…' : 'Try again'}
            </button>
            <StartInvestigationDialog datasetId={item.dataset_id}>
              <button type="button" className={action('quiet')}>Look into something else</button>
            </StartInvestigationDialog>
          </div>
        </div>
      )}
      {(item.steps.length > 0 || !failed) && (
        <ol className="mt-10 border-t border-ink" aria-live="polite">
          {item.steps.map((s, i) => {
            const latest = i === item.steps.length - 1 && !failed
            return (
              <li
                key={`${s.key}-${i}`}
                className="flex items-center gap-4 border-b border-ink/20 py-4 duration-300 animate-in fade-in-0 slide-in-from-bottom-2 motion-reduce:animate-none"
              >
                <span className="grid h-5 w-5 shrink-0 place-items-center" aria-hidden>
                  {latest ? (
                    <span className="h-2.5 w-2.5 animate-ticker-pulse bg-ink motion-reduce:animate-none" />
                  ) : (
                    <Check className="h-4 w-4" />
                  )}
                </span>
                <span className={cn('heading-display text-xl', !latest && 'text-ink-mute')}>{s.text}</span>
              </li>
            )
          })}
          {!item.steps.length && !failed && <li className="heading-display py-4 text-xl">Opening the data</li>}
        </ol>
      )}
      {!failed && (
        <>
          <p className="mt-5 text-sm text-ink-mute">Usually under half a minute. You can leave this page and come back.</p>
          <StillWorking checking={checking} onCheck={onCheck} />
        </>
      )}
    </div>
  )
}

function Finished({ item, result }: { item: InvestigationDetail; result: InvestigationResult }) {
  const router = useRouter()
  const remove = useDeleteInvestigation()
  const [deleting, setDeleting] = useState(false)
  const { canEdit } = useWorkspace()
  return (
    <>
      <WriteUp
        result={result}
        datasetId={item.dataset_id}
        byline={
          <p className="sm:py-2">
            <Link href="/investigations" className="link hover:text-ink">Investigations</Link>, from{' '}
            <Link href={`/datasets/${item.dataset_id}`} className="link hover:text-ink">{item.dataset_name}</Link>,{' '}
            {relativeTime(item.completed_at ?? item.created_at)}
            {item.started_by && ` by ${item.started_by}`}
            {item.question && <span className="mt-1 block text-ink">You asked: {item.question}</span>}
          </p>
        }
        actions={
          <>
            {/* The PDF carries the ending, so a changed one needs a new PDF. */}
            <PdfButton key={item.outcome?.at ?? ''} investigationId={item.id} />
            {canEdit && <ShareDialog id={item.id} />}
          </>
        }
        ending={hasOutcome(item, canEdit) && <Outcome item={item} canEdit={canEdit} />}
        receipts="The queries this page rests on, each with its result. Run one again to check it yourself, or change it and see what happens."
      >
        <footer className="flex flex-wrap items-center gap-x-6 gap-y-3 border-t border-ink pt-6">
          <StartInvestigationDialog datasetId={item.dataset_id}>
            <button type="button" className={action('secondary')}>Investigate something else</button>
          </StartInvestigationDialog>
          <Link href={`/ask?dataset=${item.dataset_id}`} className={action('quiet')}>Ask a question about this data</Link>
          {canEdit && (
            <button type="button" onClick={() => setDeleting(true)} className={action('quiet', 'sm:ml-auto')}>Delete</button>
          )}
        </footer>
      </WriteUp>
      <DeleteDialog
        open={deleting}
        onClose={() => setDeleting(false)}
        pending={remove.isPending}
        title="Delete this investigation?"
        description="The write-up, its receipts and any shared link will be gone for good. The dataset stays."
        onConfirm={() => remove.mutate(item.id, { onSuccess: () => router.push('/investigations') })}
      />
    </>
  )
}
