'use client'

import { useGoogleLogin, type TokenResponse } from '@react-oauth/google'
import { useRouter } from 'next/navigation'
import { useState } from 'react'
import { toast } from 'sonner'
import { api, ApiError, setTokens } from '@/lib/api'

interface Props {
  /** Optional next-path to push after success. Defaults to /datasets. */
  next?: string
  /** Optional override for the button label */
  text?: 'signin_with' | 'signup_with' | 'continue_with'
}

type RuntimeTokenResponse = TokenResponse & { id_token?: string }

function GoogleLoginButton({ next, text }: Required<Props>) {
  const router = useRouter()
  const [pending, setPending] = useState(false)

  const login = useGoogleLogin({
    // openid scope causes Google to include id_token in the token response
    scope: 'openid email profile',
    onSuccess: async (tokenResponse: RuntimeTokenResponse) => {
      const credential = tokenResponse.id_token
      if (!credential) {
        toast.error('Google sign-in returned no credential')
        return
      }
      setPending(true)
      try {
        const tokens = await api.auth.google(credential)
        setTokens(tokens.access_token, tokens.refresh_token)
        toast.success('Signed in with Google')
        router.push(next)
      } catch (err) {
        toast.error(err instanceof ApiError ? err.message : 'Google sign-in failed')
      } finally {
        setPending(false)
      }
    },
    onError: () => toast.error('Google sign-in failed'),
  })

  const label =
    text === 'signin_with' ? 'Sign in with Google' :
    text === 'signup_with' ? 'Sign up with Google' :
    'Continue with Google'

  return (
    <button
      type="button"
      onClick={() => login()}
      disabled={pending}
      className="flex w-full items-center justify-center gap-3 rounded-md border border-gray-300 bg-white px-4 py-2.5 text-sm font-medium text-gray-700 shadow-sm transition-colors hover:bg-gray-50 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:ring-offset-1 disabled:cursor-not-allowed disabled:opacity-60 dark:border-gray-600 dark:bg-gray-800 dark:text-gray-200 dark:hover:bg-gray-700"
    >
      <svg width="18" height="18" viewBox="0 0 18 18" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">
        <g fill="none" fillRule="evenodd">
          <path d="M17.64 9.2a10.34 10.34 0 0 0-.164-1.84H9v3.48h4.844a4.14 4.14 0 0 1-1.796 2.716v2.258h2.908c1.702-1.567 2.684-3.875 2.684-6.615z" fill="#4285F4"/>
          <path d="M9 18c2.43 0 4.467-.806 5.956-2.18l-2.909-2.259c-.806.54-1.837.86-3.047.86-2.344 0-4.328-1.584-5.036-3.711H.957v2.332A8.997 8.997 0 0 0 9 18z" fill="#34A853"/>
          <path d="M3.964 10.71A5.41 5.41 0 0 1 3.682 9c0-.593.102-1.17.282-1.71V4.958H.957A8.996 8.996 0 0 0 0 9c0 1.452.348 2.827.957 4.042l3.007-2.332z" fill="#FBBC05"/>
          <path d="M9 3.58c1.321 0 2.508.454 3.44 1.345l2.582-2.58C13.463.891 11.426 0 9 0A8.997 8.997 0 0 0 .957 4.958L3.964 6.29C4.672 4.163 6.656 3.58 9 3.58z" fill="#EA4335"/>
        </g>
      </svg>
      <span>{pending ? 'Signing in…' : label}</span>
    </button>
  )
}

/**
 * Renders a "Sign in with Google" button using useGoogleLogin (custom button, no iframe).
 *
 * Using GoogleLogin renders Google's button inside a cross-origin iframe. When clicked,
 * window.open() is triggered via a MessageChannel relay, which ad-blockers and strict
 * popup-blockers intercept. useGoogleLogin calls window.open() directly from onClick,
 * satisfying the "direct user gesture" requirement browsers enforce.
 *
 * Renders nothing if NEXT_PUBLIC_GOOGLE_CLIENT_ID is not configured.
 */
export function GoogleSignInButton({ next = '/datasets', text = 'continue_with' }: Props) {
  if (!process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID) return null
  return <GoogleLoginButton next={next} text={text} />
}
