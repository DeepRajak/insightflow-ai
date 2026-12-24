'use client'

import { Pencil } from 'lucide-react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { use, useEffect, useMemo, useRef, useState } from 'react'
import { toast } from 'sonner'

import { AddDialog, type AddKind } from '@/components/dashboard/add-dialog'
import { Board, BoardHolder } from '@/components/dashboard/board'
import { BoardEditor } from '@/components/dashboard/board-editor'
import { dataDate, longDay } from '@/components/dashboard/dates'
import { EmptyBoard } from '@/components/dashboard/empty-board'
import { ShareDialog } from '@/components/dashboard/share-dialog'
import { contentOf, genId, hasContent, isBlankNote, titleOf, type FigureWidget, type Widget } from '@/components/dashboard/types'
import { useTitle } from '@/components/dashboard/use-title'
import { action } from '@/components/shared/action'
import { DeleteDialog } from '@/components/shared/delete-dialog'
import { PageHead } from '@/components/shared/page-head'
import { WakingNotice } from '@/components/shared/waking'
import { useBoardDraft, useDashboard, useDeleteDashboard, type BoardDraft } from '@/hooks/use-dashboards'
import { useWorkspace } from '@/hooks/use-workspace'
import { ApiError, type DashboardDetail } from '@/lib/api'

export default function DashboardPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params)
  const { data, error, isFetching, refetch } = useDashboard(id)

  // Deleted, though a copy from before may still be in memory.
  const gone = error instanceof ApiError && error.status === 404
  if (data && !gone) return <Open key={id} board={data} fetching={isFetching} refetch={() => void refetch()} />
  if (error) {
    return (
      <div role="alert" className="max-w-lg py-10">
        <h1 className="heading-display text-4xl">{gone ? 'This dashboard is not here' : 'This dashboard did not load'}</h1>
        <p className="mt-3 text-ink-mute">
          {gone ? 'It may have been deleted, or it belongs to another workspace.' : 'Nothing is lost. The server may still be waking up.'}
        </p>
        {gone ? (
          <Link href="/dashboards" className={action('secondary', 'mt-6')}>All dashboards</Link>
        ) : (
          <button type="button" onClick={() => refetch()} className={action('secondary', 'mt-6')}>Try again</button>
        )}
      </div>
    )
  }
  return (
    <div className="space-y-8">
      <div className="h-9" />
      <div className="h-32 border-b border-ink">
        <div className="h-16 max-w-lg animate-pulse bg-ink/10" />
        <WakingNotice pending className="mt-3" />
      </div>
      <BoardHolder />
    </div>
  )
}

/** What the add dialog is open for: adding, or pointing an existing figure at a measure. */
type Adding = { kind: AddKind; figure?: FigureWidget } | null

function Open({ board, fetching, refetch }: { board: DashboardDetail; fetching: boolean; refetch: () => void }) {
  const { canEdit } = useWorkspace()
  const draft = useBoardDraft(board)
  const content = useMemo(() => contentOf(board), [board])
  const [adding, setAdding] = useState<Adding>(null)
  const [editing, setEditing] = useState<string | null>(null)
  const [toasts] = useState(() => new Set<string | number>())
  const addButton = useRef<HTMLButtonElement>(null)
  useTitle(draft.name)

  // Saved at once, because its content comes from the server.
  const add = (...widgets: Widget[]) => draft.change({ widgets: [...draft.latest().widgets, ...widgets] }, true)

  function addNote() {
    const id = genId()
    draft.change({ widgets: [...draft.latest().widgets, { id, type: 'text', size: 6, config: {} }] })
    setEditing(id)
  }

  function remove(widget: Widget) {
    const at = draft.latest().widgets.findIndex((w) => w.id === widget.id)
    if (at < 0) return
    draft.change({ widgets: draft.latest().widgets.filter((w) => w.id !== widget.id) })
    setTimeout(() => addButton.current?.focus({ preventScroll: true }))
    const id = toast(`Removed ${titleOf(widget, content) ?? 'the note'}`, {
      duration: 10_000,
      action: {
        label: 'Undo',
        onClick: () => {
          const now = draft.latest().widgets
          if (!now.some((w) => w.id === widget.id)) draft.change({ widgets: [...now.slice(0, at), widget, ...now.slice(at)] })
        },
      },
    })
    toasts.add(id)
  }
  // An undo after leaving would bring back this version of the page over a newer one.
  useEffect(() => () => toasts.forEach((id) => toast.dismiss(id)), [toasts])

  function follow(figure: FigureWidget, config: FigureWidget['config']) {
    // A new id, so the value of the old measure is never shown under the new name.
    const next: FigureWidget = { ...figure, id: genId(), config: { ...config, view: figure.config.view ?? config.view } }
    draft.change({ widgets: draft.latest().widgets.map((w) => (w.id === figure.id ? next : w)) }, true)
    setAdding(null)
  }

  const shared = board.is_public && board.public_slug
  const empty = !draft.widgets.some((w) => canEdit || !isBlankNote(w))
  const facts = [
    board.as_of && draft.widgets.some((w) => w.type !== 'text' && hasContent(w, content)) && `${dataDate(board.as_of)}.`,
    canEdit && shared && `Anyone with the link can see this${board.share_expires_at ? ` until ${longDay(board.share_expires_at)}` : ''}.`,
  ].filter(Boolean)

  return (
    <div className="space-y-8">
      <PageHead
        back={{ href: '/dashboards', label: 'Dashboards' }}
        title={<Title name={draft.name} onChange={canEdit ? (name) => draft.change({ name }, true) : undefined} />}
        actions={canEdit && (
          <>
            <SaveWord draft={draft} />
            {!empty && (
              <button ref={addButton} type="button" onClick={() => setAdding({ kind: 'figure' })} className={action()}>
                Add a figure or chart
              </button>
            )}
            {!empty && <button type="button" onClick={addNote} className={action('secondary')}>Add a note</button>}
            <ShareDialog board={board} flush={draft.flush}>
              <button type="button" className={action('secondary')}>Share</button>
            </ShareDialog>
          </>
        )}
      >
        {facts.join(' ')}
      </PageHead>
      {canEdit && <SaveProblem draft={draft} />}

      {empty ? (
        canEdit ? (
          <EmptyBoard onStart={(w) => add(...w)} onAdd={(kind) => setAdding({ kind })} onNote={addNote} />
        ) : (
          <p className="py-10 text-lg text-ink-mute">Nothing has been put on this dashboard yet.</p>
        )
      ) : canEdit ? (
        <BoardEditor
          draft={draft}
          content={content}
          pending={fetching || draft.status.state === 'saving'}
          editing={editing}
          onEdit={setEditing}
          onChoose={(figure) => setAdding({ kind: 'figure', figure })}
          onRetry={() => void draft.flush().then((saved) => saved && refetch())}
          onRemove={remove}
        />
      ) : (
        <Board widgets={draft.widgets} content={content} />
      )}

      {canEdit && (
        <AddDialog
          kind={adding?.kind ?? null}
          onKind={(kind) => setAdding({ kind })}
          onClose={() => setAdding(null)}
          widgets={draft.widgets}
          onAdd={(w) => add(w)}
          onReplace={adding?.figure && ((config) => follow(adding.figure as FigureWidget, config))}
        />
      )}
      {canEdit && <div className="border-t border-ink/20 pt-6"><Delete board={board} draft={draft} /></div>}
    </div>
  )
}

/** The dashboard's name. For editors it is a button that turns into a field. */
function Title({ name, onChange }: { name: string; onChange?: (name: string) => void }) {
  const [typed, setTyped] = useState<string | null>(null)
  const button = useRef<HTMLButtonElement>(null)

  if (!onChange) return name
  if (typed === null) {
    return (
      <button
        ref={button}
        type="button"
        onClick={() => setTyped(name)}
        className="group max-w-full break-words text-left focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink"
      >
        {name}
        <span className="sr-only">, rename</span>
        <Pencil className="ml-3 inline h-5 w-5 align-baseline text-ink-mute group-hover:text-ink" aria-hidden />
      </button>
    )
  }

  function finish(keep: boolean, back = false) {
    const next = typed?.trim()
    if (keep && next && next !== name) onChange?.(next)
    setTyped(null)
    if (back) setTimeout(() => button.current?.focus())
  }
  return (
    <input
      autoFocus
      aria-label="Name of this dashboard"
      maxLength={255}
      value={typed}
      onFocus={(e) => e.currentTarget.select()}
      onChange={(e) => setTyped(e.target.value)}
      onBlur={() => finish(true)}
      onKeyDown={(e) => {
        if (e.key === 'Enter') finish(true, true)
        if (e.key === 'Escape') finish(false, true)
      }}
      className="block w-[32rem] max-w-full border-b-2 border-ink bg-transparent focus:outline-none"
    />
  )
}

/** Beside the buttons, while all is well. */
function SaveWord({ draft }: { draft: BoardDraft }) {
  const wrong = draft.clash || draft.status.state === 'failed'
  return (
    <p role="status" className="mr-1 text-sm text-ink-mute">
      {wrong ? 'Not saved' : draft.status.state === 'saving' ? 'Saving…' : 'Saved'}
    </p>
  )
}

function SaveProblem({ draft }: { draft: BoardDraft }) {
  const { state, error } = draft.status
  if (draft.clash) {
    return (
      <div role="alert" className="border-l-2 border-ink pl-4">
        <p className="max-w-prose">
          Someone else changed this dashboard after you opened it, so your last changes are not saved. They stay on this
          page until you choose.
        </p>
        <div className="mt-3 flex flex-wrap gap-3">
          <button type="button" onClick={draft.clash.takeTheirs} disabled={state === 'saving'} className={action('small')}>Open their version and drop my changes</button>
          <button type="button" onClick={draft.clash.keepMine} disabled={state === 'saving'} className={action('small')}>Save mine over theirs</button>
        </div>
      </div>
    )
  }
  if (state !== 'failed') return null
  return (
    <div role="alert" className="flex flex-wrap items-center gap-x-5 gap-y-2 border-l-2 border-ink pl-4">
      <p>The last changes are not saved. {error}</p>
      <button type="button" onClick={() => void draft.flush()} className={action('small')}>Save again</button>
    </div>
  )
}

function Delete({ board, draft }: { board: DashboardDetail; draft: BoardDraft }) {
  const router = useRouter()
  const remove = useDeleteDashboard()
  const [asking, setAsking] = useState(false)
  return (
    <>
      <button type="button" onClick={() => setAsking(true)} className={action('quiet')}>Delete this dashboard</button>
      <DeleteDialog
        open={asking}
        onClose={() => setAsking(false)}
        pending={remove.isPending}
        title={`Delete "${draft.name}"?`}
        description="The dashboard and any public link to it will be gone for good. The data and the answers stay."
        onConfirm={() =>
          remove.mutate(board.id, {
            onSuccess: () => {
              draft.drop()
              toast.success('Dashboard deleted')
              router.push('/dashboards')
            },
            onError: (e) => {
              setAsking(false)
              toast.error(e instanceof ApiError && e.status < 500 ? e.message : 'It was not deleted. Try again in a moment.')
            },
          })
        }
      />
    </>
  )
}
