'use client'

import Link from 'next/link'
import { useState } from 'react'
import { toast } from 'sonner'

import { action } from '@/components/shared/action'
import { focusField, FormError, NewPasswordField, passwordProblem, readForm, SubmitButton } from '@/components/shared/form-field'
import { WakingNotice } from '@/components/shared/waking'
import { api, setTokens } from '@/lib/api'
import { AuthPage, TextLink } from '../auth-page'
import { useSignIn } from '../use-sign-in'

const FIGURE = { step: 5, headline: 'Nearly there.', caption: 'A sample shop: the query behind the figure, printed as a receipt.' }

export function ResetForm({ token }: { token: string | null }) {
  const { signIn, pending, clear, formProblem, waiting } = useSignIn(() => '/dashboard')
  const [wrong, setWrong] = useState<string | null>(null)
  const [deadLink, setDeadLink] = useState(false)

  if (!token) {
    return (
      <AuthPage
        title="This link is incomplete"
        intro="Part of the address is missing. Open the link from the email again, or ask for a new one."
        corner={{ href: '/login', label: 'Sign in' }}
        figure={FIGURE}
      >
        <Link href="/forgot-password" className={action('primary', 'mt-8 min-h-12 w-full text-base')}>Ask for a new link</Link>
      </AuthPage>
    )
  }

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    const form = e.currentTarget
    const { password } = readForm(form)
    const problem = passwordProblem(password)
    setWrong(problem)
    clear()
    if (problem) return focusField(form, 'password')

    const error = await signIn('form', async () => {
      const tokens = await api.auth.resetPassword({ token: token as string, new_password: password })
      // Whoever was signed in here before may be someone else.
      setTokens(null, null)
      return tokens
    })
    if (error) setDeadLink(error.status === 400)
    else toast.success('Password changed. You are signed in.')
  }

  return (
    <AuthPage
      title="Choose a new password"
      intro="You are signed in afterwards. Every other device is signed out."
      corner={{ href: '/login', label: 'Sign in' }}
      figure={FIGURE}
    >
      <form onSubmit={submit} noValidate className="mt-8 space-y-5">
        <NewPasswordField label="New password" name="password" error={wrong} />
        <FormError>
          {formProblem && (
            <>
              {formProblem} {deadLink && <TextLink href="/forgot-password">Ask for a new link</TextLink>}
            </>
          )}
        </FormError>
        <SubmitButton pending={pending === 'form'} busy="Saving…" className="min-h-12 w-full text-base">
          Save and sign in
        </SubmitButton>
        <WakingNotice pending={waiting} />
      </form>
    </AuthPage>
  )
}
