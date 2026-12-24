'use client'

import { Check, LayoutDashboard } from 'lucide-react'
import Link from 'next/link'
import { useState } from 'react'

import { action } from '@/components/shared/action'
import { FIELD, PANEL } from '@/components/shared/field'
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger,
} from '@/components/ui/dialog'
import { useDashboards } from '@/hooks/use-dashboards'
import { useAddToDashboard } from '@/hooks/use-queries'
import { cn } from '@/lib/utils'

type Board = { id: string; name: string }

/** For people who may edit. Put it in a wrapping flex row: where the chart went is said beside the button. */
export function AddToDashboard({ queryId }: { queryId: string }) {
  const [open, setOpen] = useState(false)
  const [added, setAdded] = useState<Board | null>(null)
  return (
    <>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogTrigger asChild>
          <button type="button" className={action('small')}>
            <LayoutDashboard className="h-4 w-4" aria-hidden /> {added ? 'Add to another dashboard' : 'Add to a dashboard'}
          </button>
        </DialogTrigger>
        <DialogContent className={PANEL}>
          <DialogHeader>
            <DialogTitle className="heading-display pr-8 text-3xl">Add to a dashboard</DialogTitle>
            <DialogDescription className="text-base text-ink-mute">
              It goes in at the end, and follows the data from then on.
            </DialogDescription>
          </DialogHeader>
          <Choose
            queryId={queryId}
            onAdded={(board) => {
              setAdded(board)
              setOpen(false)
            }}
          />
        </DialogContent>
      </Dialog>
      <p role="status" className="text-sm empty:hidden">
        {added && (
          <span className="inline-flex flex-wrap items-center gap-x-2">
            <Check className="h-4 w-4 text-forest" aria-hidden />
            Added to
            <Link href={`/dashboards/${added.id}`} className="link inline-flex min-h-10 items-center break-words font-medium">{added.name}</Link>
          </span>
        )}
      </p>
    </>
  )
}

function Choose({ queryId, onAdded }: { queryId: string; onAdded: (board: Board) => void }) {
  const { data: boards, isError, refetch } = useDashboards()
  const add = useAddToDashboard(queryId)
  const busy = add.isPending
  const going = add.variables
  const some = Boolean(boards?.length)

  const put = (to: { id?: string; name: string }) =>
    add.mutate(to, { onSuccess: (board) => onAdded({ id: board.id, name: board.name || to.name }) })

  return (
    <div className="space-y-5">
      {!boards ? (
        isError ? (
          <p role="alert" className="text-sm leading-relaxed">
            Your dashboards did not load. <button type="button" onClick={() => void refetch()} className="link font-medium">Try again</button>, or make a new one.
          </p>
        ) : (
          <div role="status" className="h-24 animate-pulse bg-ink/5 motion-reduce:animate-none">
            <span className="sr-only">Loading your dashboards</span>
          </div>
        )
      ) : some && (
        <ul aria-label="Your dashboards" className="max-h-64 overflow-y-auto border-y border-ink/20">
          {boards.map((b) => (
            <li key={b.id} className="border-b border-ink/10 last:border-0">
              <button
                type="button"
                onClick={() => put({ id: b.id, name: b.name })}
                disabled={busy}
                className="flex min-h-12 w-full items-center justify-between gap-4 px-3 py-2 text-left font-medium hover:bg-ink hover:text-paper-card focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ink disabled:opacity-50"
              >
                <span className="min-w-0 break-words">{b.name}</span>
                <span className="shrink-0 text-sm font-normal">{busy && going?.id === b.id ? 'Adding…' : 'Add'}</span>
              </button>
            </li>
          ))}
        </ul>
      )}

      {(boards || isError) && (
        <form
          onSubmit={(e) => {
            e.preventDefault()
            const name = String(new FormData(e.currentTarget).get('name')).trim()
            if (name && !busy) put({ name })
          }}
        >
          <label htmlFor={`board-${queryId}`} className="text-sm font-medium">{some ? 'Or a new one' : 'Name for a new dashboard'}</label>
          <div className="mt-1.5 flex flex-wrap gap-2">
            <input
              id={`board-${queryId}`} name="name" required pattern=".*\S.*" title="Give it a name" maxLength={255} autoComplete="off"
              className={cn(FIELD, 'mt-0 w-auto min-w-0 flex-1 basis-48')}
            />
            <button type="submit" disabled={busy} className={action(some ? 'secondary' : 'primary')}>
              {busy && !going?.id ? 'Making it…' : 'Make it and add'}
            </button>
          </div>
        </form>
      )}

      {add.isError && (
        <p role="alert" className="border-l-2 border-ink pl-3 text-sm leading-relaxed">
          {add.error instanceof TypeError ? 'The server did not answer. Try again in a minute.' : add.error.message}
        </p>
      )}
    </div>
  )
}
