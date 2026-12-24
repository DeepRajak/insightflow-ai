'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Share2 } from 'lucide-react'
import { useState } from 'react'
import { toast } from 'sonner'

import { FormError } from '@/components/brief/form-error'
import { action } from '@/components/shared/action'
import { CopyField } from '@/components/shared/copy-field'
import { FIELD, PANEL } from '@/components/shared/field'
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger,
} from '@/components/ui/dialog'
import { problemText } from '@/hooks/use-datasets'
import { api, type ShareState } from '@/lib/api'
import { shortDate } from '@/lib/utils'

const failed = (e: unknown) => toast.error(problemText(e, 'That did not work. Try again.'))

export function ShareDialog({ id }: { id: string }) {
  const [open, setOpen] = useState(false)
  const { data, isError, refetch } = useQuery({ queryKey: ['share', id], queryFn: () => api.investigations.shareState(id) })
  function change(on: boolean) {
    setOpen(on)
    if (on) void refetch() // how often it was opened goes up while this page stays open
  }
  return (
    <Dialog open={open} onOpenChange={change}>
      <DialogTrigger asChild>
        <button type="button" className={action('small')}>
          <Share2 className="h-3.5 w-3.5" aria-hidden /> {data?.shared ? 'Shared' : 'Share'}
        </button>
      </DialogTrigger>
      <DialogContent className={PANEL}>
        <DialogHeader>
          <DialogTitle className="heading-display pr-8 text-3xl">Share this investigation</DialogTitle>
          <DialogDescription className="text-base text-ink-mute">
            Anyone with the link can read this one write-up, without an account. Nothing else in the workspace opens.
          </DialogDescription>
        </DialogHeader>
        {data ? (
          data.shared ? <Shared id={id} state={data} /> : <NotShared id={id} />
        ) : isError ? (
          <FormError onRetry={() => refetch()}>We could not check whether this is shared.</FormError>
        ) : (
          <div className="h-52 animate-pulse bg-ink/5 motion-reduce:animate-none" aria-busy="true" aria-label="Loading" />
        )}
      </DialogContent>
    </Dialog>
  )
}

function Shared({ id, state }: { id: string; state: ShareState }) {
  const qc = useQueryClient()
  const stop = useMutation({
    mutationFn: () => api.investigations.unshare(id),
    onSuccess: (s) => {
      qc.setQueryData(['share', id], s)
      toast.success('The link no longer works')
    },
    onError: failed,
  })
  return (
    <div className="space-y-4">
      <CopyField value={state.url ?? ''} label="Link to this investigation" />
      <p className="text-sm text-ink-mute">
        {state.views ? `Opened ${state.views === 1 ? 'once' : `${state.views} times`}, your own visits included.` : 'Nobody has opened it yet.'}{' '}
        {state.expires_at ? `Works until ${shortDate(state.expires_at)}.` : 'Works until you stop sharing.'}{' '}
        {state.include_receipts ? 'The queries are included.' : 'The queries are left out.'}
      </p>
      <div className="flex flex-wrap items-center gap-3">
        <a href={state.url ?? ''} target="_blank" rel="noopener" className={action('primary')}>See what they see</a>
        <button type="button" onClick={() => stop.mutate()} disabled={stop.isPending} className={action('secondary')}>
          {stop.isPending ? 'Stopping…' : 'Stop sharing'}
        </button>
      </div>
    </div>
  )
}

function NotShared({ id }: { id: string }) {
  const qc = useQueryClient()
  const share = useMutation({
    mutationFn: (body: Parameters<typeof api.investigations.share>[1]) => api.investigations.share(id, body),
    onSuccess: (s) => qc.setQueryData(['share', id], s),
    onError: failed,
  })
  return (
    <form
      className="space-y-4"
      onSubmit={(e) => {
        e.preventDefault()
        const form = new FormData(e.currentTarget)
        share.mutate({ days: Number(form.get('days')) || null, include_receipts: form.has('receipts') })
      }}
    >
      <label className="block text-sm font-medium">
        The link works for
        <select name="days" defaultValue="30" className={FIELD}>
          <option value="7">7 days</option>
          <option value="30">30 days</option>
          <option value="90">90 days</option>
          <option value="0">As long as you share it</option>
        </select>
      </label>
      <label className="flex gap-3 text-sm">
        <input type="checkbox" name="receipts" defaultChecked className="mt-0.5 h-4 w-4 shrink-0 accent-ink" />
        <span>
          Include the SQL behind each figure
          <span className="block text-ink-mute">It shows your column names. The results are shown either way.</span>
        </span>
      </label>
      <button type="submit" disabled={share.isPending} className={action('primary', 'w-full')}>
        {share.isPending ? 'Making…' : 'Make a link'}
      </button>
    </form>
  )
}
