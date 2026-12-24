'use client'

import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { toast } from 'sonner'

import { FIELD, PANEL } from '@/components/shared/field'
import { FormError, SubmitButton } from '@/components/shared/form-field'
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger,
} from '@/components/ui/dialog'
import { useCreateDashboard } from '@/hooks/use-dashboards'
import { useDatasets } from '@/hooks/use-datasets'
import { ApiError } from '@/lib/api'
import { useStarter } from './starter'

export function NewDashboardDialog({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false)
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>{children}</DialogTrigger>
      <DialogContent className={PANEL}>
        <DialogHeader>
          <DialogTitle className="heading-display text-3xl">New dashboard</DialogTitle>
          <DialogDescription className="text-base text-ink-mute">
            Start with what a dataset already shows, or with an empty page.
          </DialogDescription>
        </DialogHeader>
        <Form />
      </DialogContent>
    </Dialog>
  )
}

function Form() {
  const router = useRouter()
  const { data, isLoading } = useDatasets()
  const create = useCreateDashboard()
  const ready = data?.filter((d) => d.eda_status === 'done') ?? []
  // Undefined until the reader chooses. An empty string is their choice of an empty page.
  const [picked, setPicked] = useState<string>()
  const from = picked ?? ready[0]?.id ?? ''
  const { starter, isError } = useStarter(from)
  const [name, setName] = useState<string>()
  const suggested = ready.find((d) => d.id === from)?.name ?? ''

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    try {
      const { board, filled } = await create.mutateAsync({
        name: (name ?? suggested).trim(),
        widgets: from ? starter?.widgets ?? [] : [],
      })
      if (!filled) toast.error('The dashboard was made, but its content did not save. You can add it again.')
      router.push(`/dashboards/${board.id}`)
    } catch {
      // The reason is shown above the button.
    }
  }

  const making = create.isPending || create.isSuccess
  const waiting = isLoading || Boolean(from && !starter && !isError)
  return (
    <form onSubmit={submit} className="space-y-4">
      <label className="block text-sm font-medium">
        Start with
        <select className={FIELD} value={from} onChange={(e) => setPicked(e.target.value)} disabled={isLoading}>
          {ready.map((d) => <option key={d.id} value={d.id}>{d.name}</option>)}
          <option value="">An empty dashboard</option>
        </select>
      </label>
      <p className="min-h-12 text-sm leading-relaxed text-ink-mute" aria-live="polite">
        {!from
          ? 'You add figures, charts and notes yourself.'
          : isError
            ? 'This dataset did not load, so the dashboard would start empty.'
            : starter?.text ?? 'Looking at what this dataset has…'}
      </p>
      <label className="block text-sm font-medium">
        Name
        <input
          required
          pattern=".*\S.*"
          title="Give it a name"
          maxLength={255}
          value={name ?? suggested}
          onChange={(e) => setName(e.target.value)}
          className={FIELD}
        />
      </label>
      <FormError>
        {create.isError &&
          (create.error instanceof ApiError && create.error.status < 500
            ? create.error.message
            : 'The server did not answer. Try again in a moment.')}
      </FormError>
      {/* Busy until the new page opens, or a second press makes a second dashboard. */}
      <SubmitButton pending={making || waiting} busy={making ? 'Making…' : 'Loading…'} className="w-full">
        Make the dashboard
      </SubmitButton>
    </form>
  )
}
