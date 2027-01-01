'use client'

import { useState } from 'react'
import { toast } from 'sonner'

import { action } from '@/components/shared/action'
import { CopyField } from '@/components/shared/copy-field'
import { FIELD, PANEL } from '@/components/shared/field'
import { FormError, SubmitButton } from '@/components/shared/form-field'
import { NeedsAccount } from '@/components/shared/needs-account'
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger,
} from '@/components/ui/dialog'
import { useCurrentUser } from '@/hooks/use-current-user'
import { useShareDashboard } from '@/hooks/use-dashboards'
import { ApiError, type DashboardListItem } from '@/lib/api'
import { longDay } from './dates'

const problem = (e: unknown) => (e instanceof ApiError && e.status < 500 ? e.message : 'That did not work. Try again in a moment.')

export function ShareDialog({
  board,
  flush,
  children,
}: {
  board: DashboardListItem
  /** Save what is waiting first, so visitors get the board as it looks now. */
  flush: () => Promise<boolean>
  children: React.ReactNode
}) {
  const [open, setOpen] = useState(false)
  const { isGuest } = useCurrentUser()
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>{children}</DialogTrigger>
      <DialogContent className={PANEL}>
        <DialogHeader>
          <DialogTitle className="heading-display pr-8 text-3xl">Share this dashboard</DialogTitle>
          <DialogDescription className="text-base text-ink-mute">
            Anyone with the link can see this one dashboard, without an account. It keeps following your data. Nothing
            else in the workspace opens.
          </DialogDescription>
        </DialogHeader>
        {isGuest ? (
          <NeedsAccount to="make a public link" />
        ) : board.is_public && board.public_slug ? (
          <Shared board={board} />
        ) : (
          <NotShared board={board} flush={flush} />
        )}
      </DialogContent>
    </Dialog>
  )
}

function Shared({ board }: { board: DashboardListItem }) {
  const share = useShareDashboard(board.id)
  const url = `${window.location.origin}/d/${board.public_slug}`
  return (
    <div className="min-w-0 space-y-4">
      <CopyField value={url} label="Link to this dashboard" />
      <p className="text-sm text-ink-mute">
        {board.share_expires_at ? `Works until ${longDay(board.share_expires_at)}.` : 'Works until you stop sharing.'}{' '}
        {board.share_queries ? 'Visitors can read the queries.' : 'The queries are left out.'}
      </p>
      <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
        <a href={url} target="_blank" rel="noreferrer" className={action('secondary')}>See what they see</a>
        <button
          type="button"
          onClick={() =>
            share.mutate(null, {
              onSuccess: () => toast.success('The link no longer works'),
              onError: (e) => toast.error(problem(e)),
            })
          }
          disabled={share.isPending}
          className={action('quiet')}
        >
          {share.isPending ? 'Stopping…' : 'Stop sharing'}
        </button>
      </div>
    </div>
  )
}

function NotShared({ board, flush }: { board: DashboardListItem; flush: () => Promise<boolean> }) {
  const share = useShareDashboard(board.id)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = new FormData(e.currentTarget)
    setError(null)
    setSaving(true)
    const saved = await flush()
    setSaving(false)
    if (!saved) {
      setError('The last changes are not saved yet, so the link would show an older dashboard. Try again in a moment.')
      return
    }
    share.mutate(
      { days: Number(form.get('days')) || null, include_queries: form.has('queries') },
      { onError: (e) => setError(problem(e)) },
    )
  }

  return (
    <form className="space-y-4" onSubmit={submit}>
      <label className="block text-sm font-medium">
        The link works for
        <select name="days" defaultValue="30" className={FIELD}>
          <option value="7">7 days</option>
          <option value="30">30 days</option>
          <option value="90">90 days</option>
          <option value="0">As long as you share it</option>
        </select>
      </label>
      <label className="flex gap-3 py-1 text-sm">
        <input type="checkbox" name="queries" defaultChecked className="mt-0.5 h-4 w-4 shrink-0 accent-ink" />
        <span>
          Include the query behind each figure and chart
          <span className="block text-ink-mute">It shows your column names. The results are shown either way.</span>
        </span>
      </label>
      <FormError>{error}</FormError>
      <SubmitButton pending={saving || share.isPending} busy="Making…" className="w-full">Make a link</SubmitButton>
    </form>
  )
}
