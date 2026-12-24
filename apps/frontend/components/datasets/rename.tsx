'use client'

import { Pencil } from 'lucide-react'
import { useState } from 'react'

import { action } from '@/components/shared/action'
import { FIELD, PANEL } from '@/components/shared/field'
import {
  Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger,
} from '@/components/ui/dialog'
import { problemText, useRename } from '@/hooks/use-datasets'

export function Rename({ id, name }: { id: string; name: string }) {
  const [open, setOpen] = useState(false)
  const rename = useRename(id)
  return (
    <Dialog
      open={open}
      onOpenChange={(v) => {
        setOpen(v)
        rename.reset()
      }}
    >
      <DialogTrigger asChild>
        <button type="button" className={action('small')}><Pencil className="h-3.5 w-3.5" aria-hidden /> Rename</button>
      </DialogTrigger>
      <DialogContent className={PANEL}>
        <DialogHeader>
          <DialogTitle className="heading-display text-3xl">Rename this dataset</DialogTitle>
          <DialogDescription className="text-base text-ink-mute">Links, questions and goals keep working.</DialogDescription>
        </DialogHeader>
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            const next = String(new FormData(e.currentTarget).get('name')).trim()
            if (!next || next === name) setOpen(false)
            else rename.mutate(next, { onSuccess: () => setOpen(false) })
          }}
        >
          <label className="block text-sm font-medium">
            Name
            <input name="name" defaultValue={name} required maxLength={255} autoComplete="off" className={FIELD} />
          </label>
          {rename.isError && <p role="alert" className="text-sm text-vermillion-ink">{problemText(rename.error, 'Could not save the name.')}</p>}
          <button type="submit" disabled={rename.isPending} className={action('primary', 'w-full')}>
            {rename.isPending ? 'Saving…' : 'Save the name'}
          </button>
        </form>
      </DialogContent>
    </Dialog>
  )
}
