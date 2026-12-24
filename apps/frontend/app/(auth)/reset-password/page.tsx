import type { Metadata } from 'next'

import { ResetForm } from './form'

// The address holds a one-time token, so it is never sent on as a referrer.
export const metadata: Metadata = {
  title: 'Choose a new password',
  robots: { index: false },
  referrer: 'no-referrer',
}

export default async function ResetPasswordPage({ searchParams }: { searchParams: Promise<{ token?: string | string[] }> }) {
  const { token } = await searchParams
  return <ResetForm token={typeof token === 'string' ? token : null} />
}
