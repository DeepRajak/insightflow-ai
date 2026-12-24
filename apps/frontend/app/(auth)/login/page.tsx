import type { Metadata } from 'next'

import { LoginForm } from './form'

export const metadata: Metadata = {
  title: 'Sign in',
  description: 'Sign in to InsightFlow with Google or your email address.',
  // Shared links and invites switch the referrer off, and that would stick after a click to this page.
  // Google needs to see which site is asking.
  referrer: 'strict-origin-when-cross-origin',
}

export default function LoginPage() {
  return <LoginForm />
}
