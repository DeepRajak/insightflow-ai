'use client'

import { Trash2 } from 'lucide-react'
import Link from 'next/link'
import { useState } from 'react'
import { toast } from 'sonner'

import { NeedsData } from '@/components/brief/needs-data'
import { Sparkline } from '@/components/charts/sparkline'
import { dataDate, longDay } from '@/components/dashboard/dates'
import { NewDashboardDialog } from '@/components/dashboard/new-dialog'
import { readWidgets } from '@/components/dashboard/types'
import { action } from '@/components/shared/action'
import { DeleteDialog } from '@/components/shared/delete-dialog'
import { LoadError } from '@/components/shared/load-error'
import { PageHead } from '@/components/shared/page-head'
import { WakingNotice } from '@/components/shared/waking'
import { useDashboards, useDeleteDashboard } from '@/hooks/use-dashboards'
import { useDatasets } from '@/hooks/use-datasets'
import { useWorkspace } from '@/hooks/use-workspace'
import { ApiError, type DashboardListItem } from '@/lib/api'

const LISTED = 4

export default function DashboardsPage() {
  const { canEdit } = useWorkspace()
  const { data, isLoading, isError, refetch } = useDashboards()
  const [deleting, setDeleting] = useState<DashboardListItem | null>(null)

  return (
    <div className="space-y-10">
      <PageHead
        title="Dashboards"
        actions={canEdit && Boolean(data?.length) && (
          <NewDashboardDialog><button type="button" className={action()}>New dashboard</button></NewDashboardDialog>
        )}
      >
        Figures and charts on one page. They follow your data, and you can send the page to anyone with a link.
      </PageHead>

      {isLoading && (
        <div>
          <WakingNotice pending className="mb-4" />
          <div className="space-y-3" role="status" aria-label="Loading your dashboards">
            {[0, 1, 2].map((i) => <div key={i} className="h-20 animate-pulse bg-ink/10 motion-reduce:animate-none" />)}
          </div>
        </div>
      )}
      {isError && !data && <LoadError what="your dashboards" onRetry={() => refetch()} />}
      {data?.length === 0 && <Empty canEdit={canEdit} />}
      {Boolean(data?.length) && (
        <ul className="-mt-4">
          {data?.map((d) => <Row key={d.id} board={d} onDelete={canEdit ? () => setDeleting(d) : undefined} />)}
        </ul>
      )}
      <Delete board={deleting} onClose={() => setDeleting(null)} />
    </div>
  )
}

function Empty({ canEdit }: { canEdit: boolean }) {
  const { data: datasets } = useDatasets()
  const { current } = useWorkspace()
  const noData = datasets && !datasets.some((d) => d.eda_status === 'done')
  const readsOnly = Boolean(current) && !canEdit // not while their role is still loading
  return (
    <div className="grid gap-x-14 gap-y-10 lg:grid-cols-12">
      <div className="lg:col-span-6">
        <h2 className="heading-display text-3xl">No dashboards yet</h2>
        <p className="mt-3 max-w-lg leading-relaxed text-ink-mute">
          {readsOnly
            ? 'An editor or admin of this workspace can make the first one.'
            : 'The first one can fill itself: pick a dataset, and it starts with the main figures, their trend and the answers you already have.'}
        </p>
        {canEdit && (noData ? (
          <NeedsData className="mt-6" />
        ) : (
          <NewDashboardDialog><button type="button" className={action('primary', 'mt-6')}>Make a dashboard</button></NewDashboardDialog>
        ))}
      </div>
      <Example />
    </div>
  )
}

const shape = (...latest: number[]) =>
  [28.6, 28.4, 28.9, 30.1, 29.6, 29.8, 28.8, 29.7, 28.1, 30, 28.7, 30.4, ...latest].map((value, i) => ({ period: String(i), value }))
const FIGURES = [
  { name: 'Revenue', value: '25,268', change: '−12.6%', points: shape(29.2, 28.9, 25.3) },
  { name: 'Orders', value: '479', change: '−4.4%', points: shape(27.9, 28.9, 27.6) },
]
const PARTS = [['Trail Pack', '9,870', 100], ['Rain Shell', '7,412', 75], ['Camp Mug', '4,105', 42], ['Wool Socks', '3,881', 39]] as const

/** Made up, and labelled so: what a small one looks like. */
function Example() {
  return (
    <figure className="border border-ink bg-paper-card p-5 sm:p-6 lg:col-span-6">
      <figcaption className="text-sm text-ink-mute">An example, not your data</figcaption>
      <p className="heading-display mt-3 text-2xl">Weekly trading</p>
      <dl className="mt-4 grid grid-cols-2 gap-3">
        {FIGURES.map(({ name, value, change, points }) => (
          <div key={name} className="border border-ink/25 p-4">
            <dt className="text-sm">{name}</dt>
            <dd>
              <span className="mt-1 block text-2xl font-semibold">{value}</span>
              <span className="tabular mt-1 block text-sm">{change} <span className="text-ink-mute">on the week before</span></span>
              <Sparkline points={points} />
            </dd>
          </div>
        ))}
      </dl>
      <div className="mt-3 border border-ink/25 p-4">
        <p className="text-sm">Revenue by product</p>
        <ul className="tabular mt-3 space-y-2 text-sm">
          {PARTS.map(([name, value, width]) => (
            <li key={name} className="grid grid-cols-[6rem_1fr_3rem] items-center gap-3">
              {name}
              <span className="h-3 bg-ink" style={{ width: `${width}%` }} />
              <span className="text-right">{value}</span>
            </li>
          ))}
        </ul>
      </div>
    </figure>
  )
}

/** "Revenue, Quantity, Order count and 4 more" */
function whatIsOn(board: DashboardListItem): string {
  const shows = [...new Set(board.shows)]
  if (!shows.length) return readWidgets(board.layout_json).length ? 'Notes only' : 'Nothing on it yet'
  const more = shows.length - LISTED
  if (more > 1) return `${shows.slice(0, LISTED).join(', ')} and ${more} more`
  return shows.length > 1 ? `${shows.slice(0, -1).join(', ')} and ${shows.at(-1)}` : shows[0]
}

function Row({ board, onDelete }: { board: DashboardListItem; onDelete?: () => void }) {
  return (
    <li className="group relative flex items-center gap-4 border-b border-ink/20 py-5">
      <div className="grid min-w-0 flex-1 gap-x-10 gap-y-2 lg:grid-cols-[minmax(0,1fr)_18rem] lg:items-center">
        <div className="min-w-0">
          <h2 className="heading-display break-words text-2xl">
            <Link
              href={`/dashboards/${board.id}`}
              className="underline-offset-4 after:absolute after:inset-0 focus-visible:outline-none focus-visible:after:outline focus-visible:after:outline-2 focus-visible:after:outline-ink group-hover:underline"
            >
              {board.name}
            </Link>
          </h2>
          <p className="mt-1 max-w-3xl break-words text-ink-mute">{whatIsOn(board)}</p>
        </div>
        <div className="text-sm text-ink-mute">
          {board.as_of && <p>{dataDate(board.as_of)}</p>}
          <p>
            {board.is_public
              ? `Anyone with the link can see it${board.share_expires_at ? ` until ${longDay(board.share_expires_at)}` : ''}`
              : 'Only your workspace can see it'}
          </p>
        </div>
      </div>
      {onDelete && (
        <button
          type="button"
          onClick={onDelete}
          aria-label={`Delete ${board.name}`}
          className="relative z-10 grid h-10 w-10 shrink-0 place-items-center text-ink-mute transition-colors hover:bg-ink hover:text-paper-card focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink"
        >
          <Trash2 className="h-4 w-4" aria-hidden />
        </button>
      )}
    </li>
  )
}

function Delete({ board, onClose }: { board: DashboardListItem | null; onClose: () => void }) {
  const remove = useDeleteDashboard()
  return (
    <DeleteDialog
      open={board !== null}
      onClose={onClose}
      pending={remove.isPending}
      title={`Delete "${board?.name ?? 'this dashboard'}"?`}
      description="The dashboard and any public link to it will be gone for good. The data and the answers stay."
      onConfirm={() =>
        board &&
        remove.mutate(board.id, {
          onSuccess: () => toast.success('Dashboard deleted'),
          onError: (e) => toast.error(e instanceof ApiError && e.status < 500 ? e.message : 'It was not deleted. Try again in a moment.'),
          onSettled: onClose,
        })
      }
    />
  )
}
