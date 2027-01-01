'use client'

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import Link from 'next/link'
import { use, useEffect, useState } from 'react'

import { action } from '@/components/shared/action'
import { WakingNotice } from '@/components/shared/waking'
import { useCurrentUser } from '@/hooks/use-current-user'
import { problemText } from '@/hooks/use-datasets'
import { openWorkspace } from '@/hooks/use-workspace'
import { api, ApiError, getAccessToken, signOut } from '@/lib/api'

const CAN = {
  viewer: 'You will be able to read everything there, ask questions and start investigations.',
  editor: 'You will be able to add data and change definitions, goals and dashboards.',
  admin: 'You will be able to manage people, delivery and everything else in it.',
  owner: '',
} as const

export default function InvitePage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = use(params)
  return (
    <div className="flex min-h-screen flex-col bg-background">
      <header className="border-b-2 border-ink">
        <div className="container flex h-16 items-center">
          <Link href="/" className="heading-display text-2xl sm:text-3xl">InsightFlow</Link>
        </div>
      </header>
      <main className="container grid flex-1 place-items-center py-10 sm:py-16">
        <div className="min-h-80 w-full max-w-xl border border-ink bg-paper-card p-7 shadow-[8px_8px_0_#0A0A0A] sm:p-10">
          <Invite token={token} />
        </div>
      </main>
    </div>
  )
}

function Invite({ token }: { token: string }) {
  const invite = useQuery({ queryKey: ['invite', token], queryFn: () => api.invites.get(token) })
  const me = useCurrentUser()
  // Read after the first paint: the server cannot know, and both have to draw the same thing.
  const [signedIn, setSignedIn] = useState<boolean | null>(null)
  useEffect(() => setSignedIn(Boolean(getAccessToken())), [])
  const next = `?next=${encodeURIComponent(`/invite/${token}`)}`

  if (invite.error && !invite.data) {
    return invite.error instanceof ApiError && invite.error.status === 404
      ? <Ended signedIn={Boolean(signedIn)} />
      : <NotLoaded text={problemText(invite.error, 'The server did not answer.')} busy={invite.isFetching} onRetry={() => invite.refetch()} />
  }
  if (!invite.data || signedIn === null || (signedIn && me.isLoading)) return <Loading />
  if (signedIn && !me.user && me.error && getAccessToken()) {
    return <NotLoaded text="We could not check who is signed in here." busy={false} onRetry={() => me.refetch()} />
  }

  const { workspace, role, email, invited_by } = invite.data
  const { user } = me
  return (
    <>
      <h1 className="heading-display break-words text-4xl sm:text-5xl">Join {workspace}</h1>
      <p className="mt-5 break-words text-lg leading-relaxed">
        {invited_by ?? 'Someone'} invited {email}. {CAN[role]}
      </p>
      {!user ? (
        <>
          <p className="mt-4 leading-relaxed text-ink-mute">
            Use that email address, or a Google account with it, so we know it is you. You come back here afterwards.
          </p>
          <div className="mt-7 flex flex-wrap items-center gap-3">
            <Link href={`/register${next}`} className={action()}>Create an account</Link>
            <Link href={`/login${next}`} className={action('secondary')}>I have an account</Link>
          </div>
        </>
      ) : user.email.toLowerCase() !== email.toLowerCase() ? (
        <WrongPerson signedInAs={me.isGuest ? null : user.email} invited={email} next={next} />
      ) : (
        <Accept token={token} />
      )}
    </>
  )
}

function Accept({ token }: { token: string }) {
  const accept = useMutation({
    mutationFn: () => api.invites.accept(token),
    onSuccess: (w) => openWorkspace(w.id),
  })
  const joining = accept.isPending || accept.isSuccess
  return (
    <>
      <button type="button" onClick={() => accept.mutate()} disabled={joining} className={action('primary', 'mt-7')}>
        {joining ? 'Joining…' : 'Accept the invitation'}
      </button>
      <WakingNotice pending={accept.isPending} className="mt-4" />
      {accept.error && <p role="alert" className="mt-4">{problemText(accept.error, 'That did not work. Try again.')}</p>}
    </>
  )
}

function WrongPerson({ signedInAs, invited, next }: { /** Null in a demo, which has no address. */ signedInAs: string | null; invited: string; next: string }) {
  const qc = useQueryClient()
  function leaveFor(page: '/login' | '/register') {
    signOut()
    // The next person on this browser must not see cached data.
    qc.clear()
    window.location.assign(`${page}${next}`)
  }
  return (
    <>
      <p className="mt-5 break-words border-l-2 border-ink pl-4 leading-relaxed">
        {signedInAs ? `You are signed in as ${signedInAs}.` : 'You are in the demo.'} This invite is for {invited}, so it only works with that address.
      </p>
      <div className="mt-7 flex flex-wrap items-center gap-3">
        <button type="button" onClick={() => leaveFor('/login')} className={action('primary')}>Sign in with the other address</button>
        <button type="button" onClick={() => leaveFor('/register')} className={action('secondary')}>Create an account for it</button>
      </div>
      <p className="mt-5 text-sm leading-relaxed text-ink-mute">
        {signedInAs
          ? `Both sign you out here first. If you would rather join as ${signedInAs}, ask for an invite to that address.`
          : 'Both leave the demo, and you cannot get back into it.'}{' '}
        <Link href="/dashboard" className="link hover:text-ink">{signedInAs ? 'Stay signed in' : 'Stay in the demo'}</Link>
      </p>
    </>
  )
}

/** Expired, cancelled and used all look the same from here, so this says what to do in each case. */
function Ended({ signedIn }: { signedIn: boolean }) {
  return (
    <div role="alert">
      <h1 className="heading-display text-4xl">This invite no longer works</h1>
      <p className="mt-4 leading-relaxed text-ink-mute">
        An invite works once, and for a limited time. This one was used, ran out or was cancelled. If you have already
        joined, you do not need it again. If not, ask whoever sent it for a new link.
      </p>
      <Link href={signedIn ? '/dashboard' : '/login'} className={action('primary', 'mt-7')}>
        {signedIn ? 'Open InsightFlow' : 'Sign in'}
      </Link>
    </div>
  )
}

function NotLoaded({ text, busy, onRetry }: { text: string; busy: boolean; onRetry: () => void }) {
  return (
    <div role="alert">
      <h1 className="heading-display text-4xl">Your invite did not load</h1>
      <p className="mt-4 leading-relaxed text-ink-mute">{text} The invite itself is probably fine.</p>
      <button type="button" onClick={onRetry} disabled={busy} className={action('primary', 'mt-7')}>
        {busy ? 'Trying…' : 'Try again'}
      </button>
    </div>
  )
}

function Loading() {
  const bar = 'animate-pulse bg-ink/10 motion-reduce:animate-none'
  return (
    <div aria-busy="true">
      <h1 className="sr-only">Opening your invite</h1>
      <div className={`${bar} h-12 w-3/4`} />
      <div className={`${bar} mt-6 h-6 w-full`} />
      <div className={`${bar} mt-3 h-6 w-2/3`} />
      <div className={`${bar} mt-8 h-10 w-44`} />
      <WakingNotice pending className="mt-6" />
    </div>
  )
}
