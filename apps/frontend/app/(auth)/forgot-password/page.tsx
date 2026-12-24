import type { Metadata } from 'next'

import { ForgotForm } from './form'

export const metadata: Metadata = {
  title: 'Forgot your password',
  robots: { index: false },
  // Shared links and invites switch the referrer off, and that would stick after a click to this page.
  // Google needs to see which site is asking.
  referrer: 'strict-origin-when-cross-origin',
}

export default function ForgotPasswordPage() {
  return <ForgotForm />
}
