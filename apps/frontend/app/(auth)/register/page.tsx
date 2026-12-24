import type { Metadata } from 'next'

import { RegisterForm } from './form'

export const metadata: Metadata = {
  title: 'Create your account',
  description: 'Create a free InsightFlow account with Google or your email address.',
  // Shared links and invites switch the referrer off, and that would stick after a click to this page.
  // Google needs to see which site is asking.
  referrer: 'strict-origin-when-cross-origin',
}

export default function RegisterPage() {
  return <RegisterForm />
}
