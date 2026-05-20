'use client'

import { GoogleLogin, type CredentialResponse } from '@react-oauth/google'
import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { toast } from 'sonner'
import { useTheme } from 'next-themes'
import { api, ApiError, setTokens } from '@/lib/api'

interface Props {
  /** Optional next-path to push after success. Defaults to /datasets. */
  next?: string
  /** Optional override for the button label ("signin_with" | "signup_with" | "continue_with") */
  text?: 'signin_with' | 'signup_with' | 'continue_with'
}

/**
 * Renders Google's official "Sign in with Google" button.
 * Renders nothing if NEXT_PUBLIC_GOOGLE_CLIENT_ID is not configured.
 */
export function GoogleSignInButton({ next = '/datasets', text = 'continue_with' }: Props) {
  const router = useRouter()
  const { resolvedTheme } = useTheme()
  const [pending, setPending] = useState(false)

  // Render placeholder if the client_id env wasn't provided at build time.
  const clientId = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID
  if (!clientId) return null

  async function onSuccess(resp: CredentialResponse) {
    if (!resp.credential) {
      toast.error('Google sign-in returned no credential')
      return
    }
    setPending(true)
    try {
      const tokens = await api.auth.google(resp.credential)
      setTokens(tokens.access_token, tokens.refresh_token)
      toast.success('Signed in with Google')
      router.push(next)
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Google sign-in failed')
    } finally {
      setPending(false)
    }
  }

  return (
    <div
      aria-busy={pending}
      className="flex w-full justify-center [&>div]:!w-full [&_iframe]:!w-full"
    >
      <GoogleLogin
        onSuccess={onSuccess}
        onError={() => toast.error('Google sign-in failed')}
        theme={resolvedTheme === 'dark' ? 'filled_black' : 'outline'}
        size="large"
        shape="rectangular"
        text={text}
        width="320"
        useOneTap={false}
      />
    </div>
  )
}
