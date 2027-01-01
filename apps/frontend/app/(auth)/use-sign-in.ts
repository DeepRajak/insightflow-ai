'use client'

import { useQueryClient } from '@tanstack/react-query'
import { useRouter } from 'next/navigation'
import { useCallback, useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'

import { useWakeServer } from '@/components/shared/waking'
import { api, ApiError, getAccessToken, getRefreshToken, isDemo, setTokens, type TokenPair } from '@/lib/api'
import { afterSignIn } from '@/lib/utils'

type From = 'google' | 'form'

/**
 * Someone who is still signed in does not need these pages. In a demo they may sign in to their own
 * account, and creating one is done in the settings, where the demo comes along.
 */
export function useSkipWhenSignedIn(inDemo: 'stay' | 'keep') {
  const router = useRouter()
  useEffect(() => {
    if (!getAccessToken()) return
    if (isDemo()) {
      if (inDemo === 'keep') router.replace('/settings')
      return
    }
    // Also puts back the flag cookie, or the middleware would send them straight back here.
    setTokens(getAccessToken(), getRefreshToken())
    router.replace(afterSignIn())
  }, [router, inDemo])
}

/** Signing in, by any of the ways: one request at a time, one message about what went wrong. */
export function useSignIn(goTo: () => string = afterSignIn) {
  const router = useRouter()
  const qc = useQueryClient()
  const asleep = useWakeServer()
  const [pending, setPending] = useState<From | null>(null)
  const [problem, setProblem] = useState<{ from: From; text: string } | null>(null)

  /** Google can answer twice, after a double click or while the form is being sent. The first request wins. */
  const busy = useRef(false)

  /** Resolves to the error, or null once the person is on their way in. */
  async function signIn(from: From, ask: () => Promise<TokenPair>): Promise<ApiError | null> {
    setProblem(null)
    busy.current = true
    setPending(from)
    try {
      const tokens = await ask()
      if (isDemo()) {
        // Nothing of the demo may show up in the account.
        setTokens(null, null)
        qc.clear()
      }
      setTokens(tokens.access_token, tokens.refresh_token)
      // Stays until it is closed: it says that a password ended.
      if (tokens.notice) toast.warning(tokens.notice, { duration: Infinity, closeButton: true })
      router.replace(goTo())
      return null
    } catch (e) {
      const error = e instanceof ApiError ? e : new ApiError('That did not work. Try again.', 500)
      setProblem({ from, text: error.message })
      setPending(null)
      busy.current = false
      return error
    }
  }

  const onProblem = useCallback((text: string | null) => setProblem(text ? { from: 'google', text } : null), [])

  return {
    signIn,
    pending,
    clear: () => setProblem(null),
    formProblem: problem?.from === 'form' ? problem.text : null,
    /** For the "waking up" notice: someone is waiting, or the server has not answered at all yet. */
    waiting: asleep || pending !== null,
    google: {
      pending: pending === 'google',
      problem: problem?.from === 'google' ? problem.text : null,
      onProblem,
      onCode: (code: string) => {
        if (!busy.current) void signIn('google', () => api.auth.google(code))
      },
    },
  }
}
