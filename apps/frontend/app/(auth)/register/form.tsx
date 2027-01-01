'use client'

import { useState } from 'react'
import { toast } from 'sonner'

import {
  emailProblem,
  focusField,
  FormError,
  NewPasswordField,
  passwordProblem,
  readForm,
  SubmitButton,
  TextField,
} from '@/components/shared/form-field'
import { GoogleSignIn } from '@/components/shared/google-sign-in'
import { WakingNotice } from '@/components/shared/waking'
import { api } from '@/lib/api'
import { AuthPage, TextLink, useNext } from '../auth-page'
import { useSignIn, useSkipWhenSignedIn } from '../use-sign-in'

type Errors = Partial<Record<'name' | 'email' | 'password', string | null>>

export function RegisterForm() {
  useSkipWhenSignedIn('keep')
  const next = useNext()
  const { signIn, pending, clear, formProblem, waiting, google } = useSignIn()
  const [errors, setErrors] = useState<Errors>({})
  const [taken, setTaken] = useState(false)

  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault()
    if (pending) return
    const form = e.currentTarget
    const { name, email, password } = readForm(form)
    const found: Errors = {
      name: name.trim() ? null : 'Enter your name.',
      email: emailProblem(email.trim()),
      password: passwordProblem(password),
    }
    setErrors(found)
    setTaken(false)
    clear()
    const first = (['name', 'email', 'password'] as const).find((field) => found[field])
    if (first) return focusField(form, first)

    const error = await signIn('form', () => api.auth.register({ name: name.trim(), email: email.trim(), password }))
    if (!error) toast.success('Account created.')
    if (error?.status !== 409) return
    setTaken(true)
    focusField(form, 'email')
  }

  return (
    <AuthPage
      title="Create your account"
      intro="It is free, with no card to enter. Start with a file of your own or with a sample shop."
      corner={{ href: `/login${next}`, label: 'Sign in' }}
      figure={{ step: 2, headline: 'Bring a file and a question.', caption: 'A sample shop: one week of lost revenue, split by region.' }}
    >
      <div className="mt-8">
        <GoogleSignIn label="Sign up with Google" divider {...google} />
      </div>

      <form onSubmit={submit} noValidate className="mt-6 space-y-5">
        <TextField label="Name" name="name" autoComplete="name" maxLength={120} required error={errors.name} />
        <TextField
          label="Email"
          name="email"
          type="email"
          inputMode="email"
          autoComplete="email"
          required
          error={errors.email}
          {...(taken ? { 'aria-invalid': true, 'aria-describedby': 'register-error' } : {})}
        />
        <NewPasswordField label="Password" name="password" error={errors.password} />
        <FormError id="register-error">
          {formProblem && (
            <>
              {formProblem} {taken && <TextLink href={`/login${next}`}>Go to sign in</TextLink>}
            </>
          )}
        </FormError>
        <SubmitButton pending={pending === 'form'} busy="Creating your account…" className="min-h-12 w-full text-base">
          Create account
        </SubmitButton>
        <WakingNotice pending={waiting} />
      </form>

      <p className="mt-6">
        Already have an account? <TextLink href={`/login${next}`}>Sign in</TextLink>
      </p>
    </AuthPage>
  )
}
