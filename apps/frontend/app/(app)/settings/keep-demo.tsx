'use client'

import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { toast } from 'sonner'

import { Block } from '@/components/settings/parts'
import { action } from '@/components/shared/action'
import { DeleteDialog } from '@/components/shared/delete-dialog'
import {
  emailProblem, focusField, FormError, NewPasswordField, passwordProblem, readForm, SubmitButton, TextField,
} from '@/components/shared/form-field'
import { api, ApiError, keepDemo, setTokens, type User } from '@/lib/api'
import { demoEnds } from '@/lib/utils'

type Errors = Partial<Record<'name' | 'email' | 'password', string | null>>

/** Turns the demo into an account. Everything in it stays where it is. */
export function KeepDemo({ user }: { user: User }) {
  const qc = useQueryClient()
  const router = useRouter()
  const [wrong, setWrong] = useState<Errors>({})
  const keep = useMutation({
    mutationFn: api.auth.keep,
    onSuccess: (tokens) => {
      keepDemo(tokens)
      // The name and the workspace are on most pages.
      void qc.invalidateQueries()
      toast.success('The account is yours. Everything from the demo is in it.')
      router.push('/dashboard')
    },
  })
  const taken = keep.error instanceof ApiError && keep.error.status === 409

  function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = e.currentTarget
    const { name, email, password } = readForm(form)
    const found: Errors = {
      name: name.trim() ? null : 'Enter your name.',
      email: emailProblem(email.trim()),
      password: passwordProblem(password),
    }
    setWrong(found)
    keep.reset()
    const first = (['name', 'email', 'password'] as const).find((field) => found[field])
    if (first) return focusField(form, first)
    keep.mutate(
      { name: name.trim(), email: email.trim(), password },
      { onError: (error) => error instanceof ApiError && error.status === 409 && focusField(form, 'email') },
    )
  }

  return (
    <Block
      title="Create an account"
      note={`It is free, with no card to enter. Your data, questions and investigations stay. Without an account they are deleted ${demoEnds(user.ends_at)}.`}
    >
      <form onSubmit={submit} noValidate className="max-w-md space-y-4">
        <TextField label="Name" name="name" autoComplete="name" maxLength={120} required error={wrong.name} />
        <TextField
          label="Email" name="email" type="email" inputMode="email" autoComplete="email" required error={wrong.email}
          {...(taken ? { 'aria-invalid': true, 'aria-describedby': 'keep-error' } : {})}
        />
        <NewPasswordField label="Password" name="password" error={wrong.password} />
        <FormError id="keep-error">
          {keep.error ? (keep.error instanceof ApiError ? keep.error.message : 'That did not work. Try again.') : null}
        </FormError>
        <SubmitButton pending={keep.isPending || keep.isSuccess} busy="Creating your account…">Create account</SubmitButton>
      </form>
    </Block>
  )
}

export function DeleteDemo({ user }: { user: User }) {
  const qc = useQueryClient()
  const router = useRouter()
  const [asking, setAsking] = useState(false)
  const remove = useMutation({
    mutationFn: () => api.auth.deleteAccount({ confirm_email: user.email }),
    onSuccess: () => {
      setTokens(null, null)
      qc.clear()
      router.replace('/')
      toast.success('The demo and its data are deleted.')
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : 'That did not work. Try again.'),
  })
  return (
    <Block title="Delete the demo" note={`You do not have to. It is deleted ${demoEnds(user.ends_at)} by itself.`}>
      <button type="button" onClick={() => setAsking(true)} className={action('secondary')}>Delete it now</button>
      <DeleteDialog
        open={asking}
        onClose={() => setAsking(false)}
        onConfirm={() => remove.mutate()}
        pending={remove.isPending || remove.isSuccess}
        title="Delete this demo?"
        description="Everything in it goes, including any file you uploaded. This cannot be undone, but you can open a new demo."
        confirm="Delete the demo"
      />
    </Block>
  )
}
