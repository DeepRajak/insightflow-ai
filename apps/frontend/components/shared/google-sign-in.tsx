'use client'

import { GoogleOAuthProvider, useGoogleLogin } from '@react-oauth/google'
import { useEffect, useState } from 'react'

import { FormError } from '@/components/shared/form-field'
import { useAuthOptions } from '@/hooks/use-auth-options'
import { ApiError } from '@/lib/api'
import { cn } from '@/lib/utils'

const BUILT_IN_ID = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID || null
const SCRIPT_PATIENCE = 8000

const SAYS = {
  blocked:
    'Google could not load. An ad blocker or a strict network may be stopping it. Allow accounts.google.com and press the button again, or use your email.',
  popup:
    'Your browser did not open Google’s window. Allow pop-ups for this site and press the button again, or use your email.',
  refused: 'Google did not share your name and email, so you are not signed in. Press the button again to allow it, or use your email.',
  unfinished: 'Google did not finish signing you in. Press the button again, or use your email.',
  asleep: 'The server is not answering, so Google sign-in is not ready. Try again in a minute.',
}

interface Props {
  label: string
  /** The code is with our server. */
  pending: boolean
  problem: string | null
  onCode: (code: string) => void
  onProblem: (text: string | null) => void
  /** Adds "or with email" underneath, which disappears together with the button. */
  divider?: boolean
}

/**
 * Our own button around Google's pop-up. The pop-up hands back a one-time code that only our
 * server can use. Google's script loads here and nowhere else on the site.
 */
export function GoogleSignIn({ label, pending, problem, onCode, onProblem, divider = false }: Props) {
  const options = useAuthOptions()
  const [script, setScript] = useState<'loading' | 'ready' | 'blocked'>('loading')
  const [attempt, setAttempt] = useState(0)
  // Pressed before everything was in place: open Google as soon as it is.
  const [wanted, setWanted] = useState(false)

  // The server has to finish the job, so once it has answered its word counts.
  const id = options.data ? options.data.google_client_id : BUILT_IN_ID
  const unknown = options.isPending || (options.error instanceof ApiError && options.error.status >= 500)

  useEffect(() => {
    if (!id || script !== 'loading') return
    const timer = setTimeout(() => setScript('blocked'), SCRIPT_PATIENCE)
    return () => clearTimeout(timer)
  }, [id, script, attempt])

  useEffect(() => {
    if (!wanted || script !== 'blocked') return
    setWanted(false)
    onProblem(SAYS.blocked)
  }, [wanted, script, onProblem])

  if (!id && !unknown) {
    if (!BUILT_IN_ID) return null
    return (
      <div className={cn('flex flex-col justify-center gap-3', divider ? 'min-h-24' : 'min-h-12')}>
        <p className="text-ink-mute">Google sign-in is not switched on here. Use your email address.</p>
        <FormError>{problem}</FormError>
      </div>
    )
  }

  const shown = pending ? 'Signing in…' : wanted ? 'Opening Google…' : label

  async function askServerAgain() {
    onProblem(null)
    setWanted(true)
    const { isError } = await options.refetch()
    if (!isError) return
    setWanted(false)
    onProblem(SAYS.asleep)
  }

  return (
    <div>
      {id ? (
        <GoogleOAuthProvider
          key={attempt}
          clientId={id}
          // Some blockers answer with an empty script instead of refusing it.
          onScriptLoadSuccess={() => setScript(googleIsHere() ? 'ready' : 'blocked')}
          onScriptLoadError={() => setScript('blocked')}
        >
          <PopupButton
            label={shown}
            busy={pending || wanted}
            ready={script === 'ready'}
            wanted={wanted}
            onOpened={() => setWanted(false)}
            onCode={onCode}
            onProblem={onProblem}
            onEarly={() => {
              setWanted(true)
              if (script === 'blocked') {
                setScript('loading')
                setAttempt((n) => n + 1)
              }
            }}
          />
        </GoogleOAuthProvider>
      ) : options.isPending && !wanted ? (
        <div aria-hidden className="h-12 animate-pulse bg-ink/10" />
      ) : (
        <Face label={wanted ? 'Waiting for the server…' : label} busy={wanted} onClick={askServerAgain} />
      )}
      <FormError className="mt-4">{problem}</FormError>
      {divider && (
        <div className="mt-6 flex items-center gap-3">
          <span className="h-px flex-1 bg-ink/25" />
          <span className="text-sm text-ink-mute">or with email</span>
          <span className="h-px flex-1 bg-ink/25" />
        </div>
      )}
    </div>
  )
}

function googleIsHere() {
  const { google } = window as unknown as { google?: { accounts?: { oauth2?: unknown } } }
  return Boolean(google?.accounts?.oauth2)
}

function PopupButton({
  label,
  busy,
  ready,
  wanted,
  onOpened,
  onEarly,
  onCode,
  onProblem,
}: {
  label: string
  busy: boolean
  /** Google's script is in place. */
  ready: boolean
  wanted: boolean
  onOpened: () => void
  /** Pressed before the script was in place. */
  onEarly: () => void
  onCode: (code: string) => void
  onProblem: (text: string | null) => void
}) {
  const openGoogle = useGoogleLogin({
    flow: 'auth-code',
    ux_mode: 'popup',
    // Always ask which account. Otherwise a browser with one Google account can never use another.
    select_account: true,
    onSuccess: ({ code }) => onCode(code),
    onError: ({ error }) => onProblem(error === 'access_denied' ? SAYS.refused : SAYS.unfinished),
    onNonOAuthError: ({ type }) => {
      if (type === 'popup_closed') return
      onProblem(type === 'popup_failed_to_open' ? SAYS.popup : SAYS.unfinished)
    },
  })

  useEffect(() => {
    if (!wanted || !ready) return
    onOpened()
    openGoogle()
  }, [wanted, ready, onOpened, openGoogle])

  function press() {
    onProblem(null)
    // Straight from the click, or browsers treat the window as an unwanted pop-up.
    if (ready) openGoogle()
    else onEarly()
  }

  return <Face label={label} busy={busy} onClick={press} />
}

function Face({ label, busy, onClick }: { label: string; busy: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={busy}
      className="inline-flex min-h-12 w-full items-center justify-center gap-3 border border-ink bg-paper-card px-5 py-3 font-medium text-ink transition-[transform,box-shadow] duration-150 hover:-translate-x-px hover:-translate-y-px hover:shadow-[3px_3px_0_#0A0A0A] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink active:translate-x-0 active:translate-y-0 active:shadow-none disabled:pointer-events-none"
    >
      <GoogleMark />
      {label}
    </button>
  )
}

/** Google's own mark. Its colours and shape are fixed by Google's branding rules. */
function GoogleMark() {
  return (
    <svg viewBox="0 0 48 48" className="h-5 w-5 shrink-0" aria-hidden="true" focusable="false">
      <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
      <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
      <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
      <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
    </svg>
  )
}
