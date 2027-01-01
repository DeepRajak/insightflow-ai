'use client'

import { useState } from 'react'

import { emailProblem, focusField, FormError, PasswordField, readForm, SubmitButton, TextField } from '@/components/shared/form-field'
import { GoogleSignIn } from '@/components/shared/google-sign-in'
import { WakingNotice } from '@/components/shared/waking'
import { api } from '@/lib/api'
import { AuthPage, TextLink, useDemoEnded, useNext } from '../auth-page'
import { useSignIn, useSkipWhenSignedIn } from '../use-sign-in'

export function LoginForm() {
  useSkipWhenSignedIn('stay')
  const demoEnded = useDemoEnded()
  const next = useNext()
  const { signIn, pending, clear, formProblem, waiting, google } = useSignIn()
  const [errors, setErrors] = useState<{ email?: string | null; password?: string | null }>({})
  const [refused, setRefused] = useState(false)

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (pending) return
    const form = e.currentTarget
    const { email, password } = readForm(form)
    const found = { email: emailProblem(email.trim()), password: password ? null : 'Enter your password.' }
    setErrors(found)
    setRefused(false)
    clear()
    if (found.email || found.password) return focusField(form, found.email ? 'email' : 'password')

    const error = await signIn('form', () => api.auth.login({ email: email.trim(), password }))
    if (error?.status !== 401) return
    setRefused(true)
    focusField(form, 'password')
  }

  const wrong = refused ? { 'aria-invalid': true, 'aria-describedby': 'login-error' } : {}
  return (
    <AuthPage
      title="Sign in"
      intro={
        demoEnded
          ? 'Your demo has ended and its data is deleted. You can open a new one below, or sign in to your account.'
          : 'Your datasets, your rules and the queries behind every answer are where you left them.'
      }
      corner={{ href: `/register${next}`, label: 'Create account' }}
      figure={{ step: 1, headline: 'Welcome back.', caption: 'A sample shop, in the week its revenue fell.' }}
    >
      <div className="mt-8">
        <GoogleSignIn label="Continue with Google" divider {...google} />
      </div>

      <form onSubmit={submit} noValidate className="mt-6 space-y-5">
        <TextField label="Email" name="email" type="email" inputMode="email" autoComplete="username" required error={errors.email} {...wrong} />
        <div>
          <PasswordField label="Password" name="password" autoComplete="current-password" required error={errors.password} {...wrong} />
          <p className="mt-1 text-sm">
            <TextLink href={`/forgot-password${next}`} className="inline-block py-2">Forgot your password?</TextLink>
          </p>
        </div>
        <FormError id="login-error">{formProblem}</FormError>
        <SubmitButton pending={pending === 'form'} busy="Signing in…" className="min-h-12 w-full text-base">Sign in</SubmitButton>
        <WakingNotice pending={waiting} />
      </form>

      <p className="mt-6">
        New here? <TextLink href={`/register${next}`}>Create an account</TextLink>
      </p>
    </AuthPage>
  )
}
