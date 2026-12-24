'use client'

import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { toast } from 'sonner'

import { action } from '@/components/shared/action'
import { DESTRUCTIVE } from '@/components/shared/delete-dialog'
import { PANEL } from '@/components/shared/field'
import { focusField, FormError, PasswordField, readForm, SubmitButton, TextField } from '@/components/shared/form-field'
import { Dialog, DialogClose, DialogContent, DialogDescription, DialogTitle, DialogTrigger } from '@/components/ui/dialog'
import { api, ApiError, setTokens, type User } from '@/lib/api'

const GOES = [
  'Your datasets, including the files you uploaded',
  'Your questions, investigations, checked documents, goals, dashboards and reports',
  'Every link you shared from your workspace, which stops working at once',
  'Your API keys, and any assistant that uses them loses access',
]

export function DeleteAccount({ user }: { user: User }) {
  const router = useRouter()
  const qc = useQueryClient()
  const [open, setOpen] = useState(false)
  const [wrong, setWrong] = useState<{ email?: string | null; password?: string | null }>({})
  const remove = useMutation({
    mutationFn: api.auth.deleteAccount,
    onSuccess: () => {
      setTokens(null, null)
      qc.clear()
      router.replace('/')
      toast.success('Your account and its data are deleted.')
    },
  })

  function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const { email, password } = readForm(e.currentTarget)
    const found = {
      email: email.trim().toLowerCase() === user.email.toLowerCase() ? null : `Type ${user.email} to confirm.`,
      password: user.has_password && !password ? 'Enter your password.' : null,
    }
    setWrong(found)
    remove.reset()
    if (found.email || found.password) return focusField(e.currentTarget, found.email ? 'email' : 'password')
    remove.mutate({ confirm_email: email.trim(), ...(user.has_password ? { password } : {}) })
  }

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        // Closing it now would look like stopping it.
        if (remove.isPending || remove.isSuccess) return
        setOpen(next)
        setWrong({})
        remove.reset()
      }}
    >
      <DialogTrigger asChild>
        <button type="button" className={action('secondary')}>Delete account</button>
      </DialogTrigger>
      <DialogContent className={PANEL}>
        <DialogTitle className="heading-display pr-8 text-3xl">Delete your account?</DialogTitle>
        <DialogDescription className="text-base leading-relaxed text-ink">
          This cannot be undone. These go with it:
        </DialogDescription>
        <ul className="list-disc space-y-1.5 pl-5 leading-relaxed">
          {GOES.map((line) => <li key={line}>{line}</li>)}
        </ul>
        <p className="leading-relaxed text-ink-mute">
          Work you did in someone else&apos;s workspace stays there, without your name.
        </p>
        <form onSubmit={submit} noValidate className="mt-2 min-w-0 space-y-4 break-words">
          <TextField label={`Type ${user.email} to confirm`} name="email" type="email" autoComplete="off" required error={wrong.email} />
          {user.has_password && (
            <PasswordField label="Your password" name="password" autoComplete="current-password" required error={wrong.password} />
          )}
          <FormError>
            {remove.error ? (remove.error instanceof ApiError ? remove.error.message : 'That did not work. Try again.') : null}
          </FormError>
          <div className="flex flex-wrap justify-end gap-3">
            <DialogClose asChild>
              <button type="button" disabled={remove.isPending} className={action('secondary')}>Keep my account</button>
            </DialogClose>
            <SubmitButton pending={remove.isPending || remove.isSuccess} busy="Deleting…" className={DESTRUCTIVE}>
              Delete everything
            </SubmitButton>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}
