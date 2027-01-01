'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { toast } from 'sonner'

import { Block, PageHead } from '@/components/settings/parts'
import { action } from '@/components/shared/action'
import {
  focusField,
  FormError,
  NewPasswordField,
  PasswordField,
  passwordProblem,
  readForm,
  SubmitButton,
  TextField,
} from '@/components/shared/form-field'
import { LoadError } from '@/components/shared/load-error'
import { useCurrentUser } from '@/hooks/use-current-user'
import { api, ApiError, setTokens, type User } from '@/lib/api'
import { DeleteAccount } from './delete-account'
import { DeleteDemo, KeepDemo } from './keep-demo'

const sentence = (e: unknown) => (e instanceof ApiError ? e.message : 'That did not work. Try again.')

export default function AccountPage() {
  const { user, isGuest, error, refetch } = useCurrentUser()
  return (
    <div className="space-y-14">
      <PageHead title={isGuest ? 'Keep this demo' : 'Account'}><Usage /></PageHead>
      {user && isGuest ? (
        <>
          <KeepDemo user={user} />
          <DeleteDemo user={user} />
        </>
      ) : user ? (
        <>
          <Details user={user} />
          <Password user={user} />
          <Block title="Delete account" note="Your account and everything in your own workspace, for good.">
            <DeleteAccount user={user} />
          </Block>
        </>
      ) : error ? (
        <LoadError what="your account" onRetry={() => refetch()} />
      ) : (
        <div className="space-y-14" aria-busy="true" aria-label="Loading your account">
          {['h-56', 'h-28', 'h-28'].map((height, i) => <div key={i} className={`${height} animate-pulse bg-ink/10`} />)}
        </div>
      )}
    </div>
  )
}

function Usage() {
  const { data, isError } = useQuery({ queryKey: ['queries', 'usage'], queryFn: api.queries.usage })
  if (isError) return <>Free.</>
  return (
    <>
      Free.{' '}
      {/* Holds its place until the figures are here. */}
      <span className={data ? undefined : 'invisible'}>
        {data?.used ?? 0} of {data?.limit ?? 200} AI calls used today. A question takes one or two.
      </span>
    </>
  )
}

function Details({ user }: { user: User }) {
  const qc = useQueryClient()
  const [wrong, setWrong] = useState<string | null>(null)
  const save = useMutation({
    mutationFn: (name: string) => api.auth.rename(name),
    onSuccess: (me) => {
      qc.setQueryData(['auth', 'me'], me)
      // Other pages show the name too: the team list and who did what.
      qc.invalidateQueries({ queryKey: ['team'] })
      toast.success('Name saved')
    },
  })

  function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const name = readForm(e.currentTarget).name.trim()
    setWrong(name ? null : 'Enter your name.')
    if (!name) return focusField(e.currentTarget, 'name')
    if (name !== user.name) save.mutate(name)
    else toast.success('Name saved')
  }

  return (
    <Block title="Your details" note="The people you share a workspace with see your name and email.">
      <dl>
        <dt className="font-medium">Email</dt>
        <dd className="mt-1 break-words text-ink-mute">{user.email}</dd>
      </dl>
      <form onSubmit={submit} noValidate className="mt-5 max-w-md space-y-4">
        <TextField label="Name" name="name" autoComplete="name" defaultValue={user.name} maxLength={120} required error={wrong} />
        <FormError>{save.error ? sentence(save.error) : null}</FormError>
        <SubmitButton pending={save.isPending} busy="Saving…">Save name</SubmitButton>
      </form>
    </Block>
  )
}

function Password({ user }: { user: User }) {
  const qc = useQueryClient()
  /** Null until it is first opened. Once it is closed again, the button that opens it takes the focus back. */
  const [open, setOpen] = useState<boolean | null>(null)
  // Someone who forgot theirs and came back in with Google does not know the current one.
  // The server accepts that for a few minutes after Google let them in.
  const [viaGoogle, setViaGoogle] = useState(false)
  const [wrong, setWrong] = useState<{ current?: string | null; password?: string | null }>({})
  const askCurrent = user.has_password && !viaGoogle

  useEffect(() => {
    if (new URLSearchParams(window.location.search).get('password') !== 'new') return
    setOpen(true)
    setViaGoogle(true)
    window.history.replaceState(null, '', '/settings')
  }, [])

  const save = useMutation({
    mutationFn: api.auth.setPassword,
    onSuccess: (tokens) => {
      setTokens(tokens.access_token, tokens.refresh_token)
      qc.setQueryData<User>(['auth', 'me'], (me) => me && { ...me, has_password: true })
      setOpen(false)
      setViaGoogle(false)
      toast.success('Password saved. Your other devices are signed out.')
      // Stays until it is closed: it says that API keys ended.
      if (tokens.notice) toast.warning(tokens.notice, { duration: Infinity, closeButton: true })
    },
    // Too long since Google. Ask for the current one after all.
    onError: (e) => viaGoogle && e instanceof ApiError && e.status === 400 && setViaGoogle(false),
  })

  function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const { current, password } = readForm(e.currentTarget)
    const found = {
      current: askCurrent && !current ? 'Enter your current password.' : null,
      password: passwordProblem(password),
    }
    setWrong(found)
    save.reset()
    if (found.current || found.password) return focusField(e.currentTarget, found.current ? 'current' : 'password')
    save.mutate({ new_password: password, ...(askCurrent ? { current_password: current } : {}) })
  }

  return (
    <Block
      title="Password"
      note={
        user.has_password
          ? 'Changing it signs you out everywhere else, and ends your API keys.'
          : 'You sign in with Google. With a password you can also sign in with your email.'
      }
    >
      {open ? (
        <form onSubmit={submit} noValidate className="max-w-md space-y-4">
          {/* Tells password managers whose password this is. */}
          <input type="email" name="username" autoComplete="username" value={user.email} readOnly hidden />
          {askCurrent && (
            <PasswordField label="Current password" name="current" autoComplete="current-password" required error={wrong.current} autoFocus />
          )}
          <NewPasswordField label="New password" name="password" error={wrong.password} autoFocus={!askCurrent} />
          <FormError>{save.error ? sentence(save.error) : null}</FormError>
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
            <SubmitButton pending={save.isPending} busy="Saving…">Save password</SubmitButton>
            <button
              type="button"
              onClick={() => {
                setOpen(false)
                setWrong({})
                save.reset()
              }}
              className={action('quiet')}
            >
              Cancel
            </button>
          </div>
        </form>
      ) : (
        <button type="button" autoFocus={open === false} onClick={() => setOpen(true)} className={action('secondary')}>
          {user.has_password ? 'Change password' : 'Set a password'}
        </button>
      )}
    </Block>
  )
}
