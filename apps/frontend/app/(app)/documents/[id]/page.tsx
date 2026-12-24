'use client'

import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { use, useRef, useState, useSyncExternalStore } from 'react'

import { PageProblem } from '@/components/brief/page-problem'
import { StillWorking } from '@/components/brief/still-working'
import { CopyCorrected } from '@/components/documents/copy-corrected'
import { FigurePanel } from '@/components/documents/figure-panel'
import { MarkedText } from '@/components/documents/marked-text'
import { Counts } from '@/components/documents/status'
import { action } from '@/components/shared/action'
import { DeleteDialog } from '@/components/shared/delete-dialog'
import { PANEL } from '@/components/shared/field'
import { PageHead } from '@/components/shared/page-head'
import { WakingNotice } from '@/components/shared/waking'
import { Dialog, DialogContent, DialogTitle } from '@/components/ui/dialog'
import { useCheckDocument, useDeleteDocument, useDocument } from '@/hooks/use-documents'
import { useWorkspace } from '@/hooks/use-workspace'
import { ApiError, type CheckedFigure, type DocumentDetail } from '@/lib/api'
import { cn, relativeTime } from '@/lib/utils'

export default function DocumentPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const { data, isLoading, error, isFetching, refetch } = useDocument(id)
  // Deleted, though a copy from before may still be in memory.
  const gone = error instanceof ApiError && error.status === 404
  if (data && !gone) return <Checked doc={data} looking={isFetching} onCheck={() => refetch()} />
  if (isLoading || !error) return <Skeleton />
  return (
    <PageProblem
      error={error}
      what="check"
      back={{ href: '/documents', label: 'See all checks' }}
      onRetry={() => refetch()}
    />
  )
}

function Skeleton() {
  const bar = 'animate-pulse bg-ink/10 motion-reduce:animate-none'
  return (
    <div aria-busy="true">
      <div className="border-b border-ink pb-8">
        <h1 className="sr-only">Loading the check</h1>
        <p className="text-sm text-ink-mute">Opening the check</p>
        <div className={cn(bar, 'mt-4 h-12 w-full max-w-2xl xl:h-14')} />
        <div className={cn(bar, 'mt-5 h-5 w-56')} />
        <WakingNotice pending className="mt-5" />
      </div>
      <div className="grid gap-x-12 gap-y-10 pt-10 lg:grid-cols-12">
        <div className={cn(bar, 'h-80 lg:col-span-7')} />
        <div className={cn(bar, 'hidden h-80 lg:col-span-5 lg:block')} />
      </div>
    </div>
  )
}

function verdict(doc: DocumentDetail, figures: CheckedFigure[]): string {
  if (doc.status === 'failed') return 'This check did not finish'
  if (doc.status === 'running') return 'Checking the figures'
  const wrong = figures.filter((f) => f.status === 'mismatch').length
  const open = figures.filter((f) => f.status !== 'mismatch' && f.status !== 'match').length
  if (wrong) return wrong === 1 ? 'One figure does not match your data' : `${wrong} figures do not match your data`
  if (open === figures.length) return 'Nothing here could be settled'
  return open ? 'No figure disagrees, but some are open' : 'Every figure matches your data'
}

const WIDE = '(min-width: 1024px)'
function useWide() {
  return useSyncExternalStore(
    (onChange) => {
      const query = matchMedia(WIDE)
      query.addEventListener('change', onChange)
      return () => query.removeEventListener('change', onChange)
    },
    () => matchMedia(WIDE).matches,
    () => true,
  )
}

function Checked({ doc, looking, onCheck }: { doc: DocumentDetail; looking: boolean; onCheck: () => void }) {
  const router = useRouter()
  const again = useCheckDocument()
  const remove = useDeleteDocument()
  const { canEdit } = useWorkspace()
  const wide = useWide()
  const [picked, setPicked] = useState<string | null>(null)
  const last = useRef<string | null>(null)
  const [deleting, setDeleting] = useState(false)
  function pick(id: string) {
    last.current = id
    setPicked(id)
  }
  const failed = doc.status === 'failed'
  // After a failure nothing is on its way, so do not leave blanks waiting.
  const figures = failed ? [] : doc.result?.figures ?? []
  const settled = figures.filter((f) => f.status !== 'waiting')
  // Until someone picks one, open the first that needs a decision.
  const figure = settled.find((f) => f.id === picked) ?? settled.find((f) => f.status === 'mismatch') ?? settled[0]
  const at = figure ? settled.indexOf(figure) : -1
  const starting = again.isPending || again.isSuccess
  const repeat = () => again.mutate({ datasetId: doc.dataset_id, text: doc.text, title: doc.title })
  const loaded = doc.result?.data_loaded_at

  const panel = figure && (
    <>
      {settled.length > 1 && (
        <div className="mb-4 flex items-center justify-between gap-4 pr-10 text-sm text-ink-mute lg:pr-0">
          <p className="tabular">Figure {at + 1} of {settled.length}</p>
          <div className="flex gap-5">
            <button type="button" disabled={at < 1} onClick={() => pick(settled[at - 1].id)} className={action('quiet')}>Previous</button>
            <button type="button" disabled={at + 1 >= settled.length} onClick={() => pick(settled[at + 1].id)} className={action('quiet')}>Next</button>
          </div>
        </div>
      )}
      <FigurePanel figure={figure} datasetId={doc.dataset_id} />
    </>
  )

  return (
    <div>
      <PageHead back={{ href: '/documents', label: 'Check a report' }} title={verdict(doc, figures)}>
        {failed || doc.status === 'running' ? 'Started' : 'Checked'} {relativeTime(doc.completed_at ?? doc.created_at)}{' '}
        {doc.started_by && `by ${doc.started_by} `}against{' '}
        <Link href={`/datasets/${doc.dataset_id}`} className="link hover:text-ink">{doc.dataset_name}</Link>
        {loaded && `, loaded ${relativeTime(loaded)}`}.
      </PageHead>
      <div className="pt-6">
        <div className="min-h-6" aria-live="polite">
          {doc.status === 'running'
            ? <p className="text-ink-mute">{figures.length ? `${settled.length} of ${figures.length} done. ` : ''}You can leave this page and come back.</p>
            : !failed && doc.result && <Counts counts={doc.result.counts} />}
        </div>
        {doc.status === 'running' && <StillWorking checking={looking} onCheck={onCheck} />}
      </div>

      {failed && (
        <div role="alert" className="mt-8 max-w-2xl border-l-2 border-ink pl-5">
          <p className="text-lg leading-relaxed">{doc.error || 'It stopped before it was done. Your text is still here.'}</p>
          <button type="button" className={action('primary', 'mt-5')} disabled={starting} onClick={repeat}>
            {starting ? 'Starting…' : 'Try again'}
          </button>
        </div>
      )}

      <div className="grid gap-x-12 gap-y-10 pt-6 lg:grid-cols-12">
        <section className="min-w-0 lg:col-span-7" aria-label="The text">
          {settled.length > 0 && <p className="mb-4 flex min-h-10 items-center text-sm text-ink-mute">Choose a marked figure to see what the data says about it.</p>}
          <div className="border border-ink bg-paper-card p-6 shadow-[6px_6px_0_#0A0A0A] md:p-10">
            {/* Pasted text is titled by its own first line, so there is nothing to add. */}
            {!doc.text.startsWith(doc.title.replace(/\.\.\.$/, '')) && (
              <p className="mb-6 break-words border-b border-ink/20 pb-4 text-sm text-ink-mute">{doc.title}</p>
            )}
            <MarkedText text={doc.text} figures={figures} selected={wide || picked ? figure?.id ?? null : null} onSelect={pick} />
          </div>
          {!!doc.result?.left_out && (
            <p className="mt-6 text-sm text-ink-mute">
              Only the first {figures.length} figures were checked. The other {doc.result.left_out} were not, so paste that part on its own.
            </p>
          )}
          {doc.status === 'done' && <CopyCorrected text={doc.text} figures={figures} />}
        </section>

        {wide ? (
          panel && (
            <aside className="min-w-0 lg:col-span-5" aria-label="The figure you chose">
              <div className="lg:sticky lg:top-24">{panel}</div>
            </aside>
          )
        ) : (
          <Dialog open={Boolean(picked && figure)} onOpenChange={(on) => !on && setPicked(null)}>
            <DialogContent
              aria-describedby={undefined}
              onCloseAutoFocus={(e) => {
                // Back to the figure in the text that was open last.
                e.preventDefault()
                document.getElementById(`figure-${last.current}`)?.focus()
              }}
              className={cn(PANEL, 'bottom-0 top-auto block w-full max-w-none translate-y-0 border-x-0 border-b-0 border-t-2 p-5 shadow-none')}
            >
              <DialogTitle className="sr-only">What the data says about this figure</DialogTitle>
              {panel}
            </DialogContent>
          </Dialog>
        )}
      </div>

      <footer className="mt-16 flex flex-wrap items-center gap-x-6 gap-y-3 border-t border-ink pt-6">
        {!failed && (
          <button type="button" className={action('secondary')} disabled={starting || doc.status === 'running'} onClick={repeat}>
            {starting ? 'Starting…' : 'Check it again'}
          </button>
        )}
        <Link href="/documents" className={action('quiet')}>Check another report</Link>
        {canEdit && <button type="button" onClick={() => setDeleting(true)} className={action('quiet', 'sm:ml-auto')}>Delete</button>}
      </footer>
      <DeleteDialog
        open={deleting}
        onClose={() => setDeleting(false)}
        pending={remove.isPending}
        title="Delete this check?"
        description="The text and its results will be gone for good. Your data stays."
        onConfirm={() => remove.mutate(doc.id, { onSuccess: () => router.push('/documents') })}
      />
    </div>
  )
}
