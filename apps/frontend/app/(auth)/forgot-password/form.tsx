'use client'

import { useState } from 'react'

import { action } from '@/components/shared/action'
import { emailProblem, focusField, FormError, readForm, SubmitButton, TextField } from '@/components/shared/form-field'
import { GoogleSignIn } from '@/components/shared/google-sign-in'
import { WakingNotice } from '@/components/shared/waking'
import { useAuthOptions } from '@/hooks/use-auth-options'
import { api, ApiError } from '@/lib/api'
import { AuthPage, TextLink, useNext } from '../auth-page'
import { useSignIn } from '../use-sign-in'

const FIGURE = { step: 1, headline: 'It happens.', caption: 'A sample shop: weekly revenue, with a drop in the last week.' }

export function ForgotForm() {
  const next = useNext()
  const options = useAuthOptions()
  const [sentTo, setSentTo] = useState<string | null>(null)
  // The form's own answer can also say that no email will come.
  const [noEmail, setNoEmail] = useState(false)

  const corner = { href: `/login${next}`, label: 'Sign in' }
  if (noEmail || options.data?.email_reset === false) {
    return <WithoutEmail corner={corner} google={Boolean(options.data?.google_client_id)} />
  }
  if (sentTo) return <Sent corner={corner} to={sentTo} onAgain={() => setSentTo(null)} />
  return (
    <AuthPage
      title="Forgot your password?"
      intro="Enter the email address of your account. We will send a link for choosing a new one."
      corner={corner}
      figure={FIGURE}
    >
      {options.isPending ? (
        <>
          <div className="mt-8 h-36 animate-pulse bg-ink/10" aria-busy="true" aria-label="Loading the form" />
          <WakingNotice pending className="mt-4" />
        </>
      ) : (
        <AskForLink onSent={setSentTo} onNoEmail={() => setNoEmail(true)} />
      )}
      {options.data?.google_client_id && (
        <p className="mt-6">
          Signed up with Google? You do not need a password. <TextLink href={`/login${next}`}>Go back and use Google</TextLink>
        </p>
      )}
    </AuthPage>
  )
}

type Corner = { href: string; label: string }

function AskForLink({ onSent, onNoEmail }: { onSent: (email: string) => void; onNoEmail: () => void }) {
  const [pending, setPending] = useState(false)
  const [wrong, setWrong] = useState<string | null>(null)
  const [failed, setFailed] = useState<string | null>(null)

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = e.currentTarget
    const email = readForm(form).email.trim()
    const problem = emailProblem(email)
    setWrong(problem)
    setFailed(null)
    if (problem) return focusField(form, 'email')
    setPending(true)
    try {
      const { email_reset } = await api.auth.forgotPassword(email)
      if (email_reset) onSent(email)
      else onNoEmail()
    } catch (err) {
      setFailed(err instanceof ApiError ? err.message : 'That did not work. Try again.')
      setPending(false)
    }
  }

  return (
    <form onSubmit={submit} noValidate className="mt-8 space-y-5">
      <TextField label="Email" name="email" type="email" inputMode="email" autoComplete="username" required error={wrong} />
      <FormError>{failed}</FormError>
      <SubmitButton pending={pending} busy="Sending…" className="min-h-12 w-full text-base">Send the link</SubmitButton>
      <WakingNotice pending={pending} />
    </form>
  )
}

function Sent({ corner, to, onAgain }: { corner: Corner; to: string; onAgain: () => void }) {
  return (
    <AuthPage
      takeFocus
      title="Check your email"
      intro={
        <span role="status">
          If <span className="break-words font-medium text-ink">{to}</span> has an account, a link is on its way. It works
          once, for an hour. Look in spam if it does not arrive.
        </span>
      }
      corner={corner}
      figure={FIGURE}
    >
      <button type="button" onClick={onAgain} className={action('secondary', 'mt-8 min-h-12 w-full text-base')}>
        Use another address or send it again
      </button>
    </AuthPage>
  )
}

/** Without an email service, proving the address through Google is the way back in. */
function WithoutEmail({ corner, google: canUseGoogle }: { corner: Corner; google: boolean }) {
  const next = useNext()
  const { google, waiting } = useSignIn(() => '/settings?password=new')
  if (!canUseGoogle) {
    return (
      <AuthPage
        title="Forgot your password?"
        intro="This site cannot send email yet, so it cannot send a link for choosing a new password. A password manager or your browser may still have the old one."
        corner={corner}
        figure={FIGURE}
      >
        <p className="mt-5 leading-relaxed text-ink-mute">
          If not, <TextLink href={`/register${next}`} className="text-ink">create a new account</TextLink> with another address.
        </p>
      </AuthPage>
    )
  }
  return (
    <AuthPage
      title="Forgot your password?"
      intro="This site cannot send email yet, so there is no link to wait for. If your address works with Google, this gets you back in:"
      corner={corner}
      figure={FIGURE}
    >
      <ol className="mt-5 list-decimal space-y-2 pl-5 leading-relaxed">
        <li>Continue with Google, using the same email address. It opens the same account.</li>
        <li>Choose a new password on the page that follows.</li>
      </ol>
      <div className="mt-8">
        <GoogleSignIn label="Continue with Google" {...google} />
      </div>
      <WakingNotice pending={waiting} className="mt-4" />
    </AuthPage>
  )
}
