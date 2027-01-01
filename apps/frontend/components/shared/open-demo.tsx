'use client'

import { useQueryClient } from '@tanstack/react-query'
import { useRouter } from 'next/navigation'
import { useRef, useState, useSyncExternalStore } from 'react'

import { FormError } from '@/components/shared/form-field'
import { serverAwake, WakingNotice } from '@/components/shared/waking'
import { api, ApiError, demoIsOver, getAccessToken, getRefreshToken, setTokens, startDemo } from '@/lib/api'
import { cn } from '@/lib/utils'

const noop = () => () => {}

/** One click to a temporary account with the sample shop in it. Someone who is signed in goes back to their own. */
export function OpenDemo({ className, noteClassName }: {
  /** How the button looks. */
  className: string
  /** For what is said below it. */
  noteClassName?: string
}) {
  const router = useRouter()
  const qc = useQueryClient()
  const [step, setStep] = useState<'waking' | 'opening' | null>(null)
  const [problem, setProblem] = useState<string | null>(null)
  const busy = useRef(false)
  // Until React has started a click would do nothing, so the button does not take one.
  const started = useSyncExternalStore(noop, () => true, () => false)

  async function open() {
    if (busy.current) return
    busy.current = true
    setProblem(null)
    try {
      if (getAccessToken() && !demoIsOver()) {
        setStep('opening')
        // Puts back the flag cookie too, or the middleware would ask them to sign in.
        setTokens(getAccessToken(), getRefreshToken())
      } else {
        setStep('waking')
        await serverAwake()
        setStep('opening')
        const tokens = await api.auth.guest()
        qc.clear()
        startDemo(tokens)
      }
      router.push('/dashboard')
    } catch (e) {
      setProblem(e instanceof ApiError ? e.message : 'That did not work. Try again.')
      setStep(null)
      busy.current = false
    }
  }

  return (
    <>
      <button
        type="button"
        onClick={open}
        disabled={!started || step !== null}
        // As wide as its longest text, so nothing beside it moves. Never faded: the words say that it is busy.
        className={cn('min-w-[12.5rem]', className, 'disabled:opacity-100')}
      >
        {step === 'waking' ? 'Waking the server…' : step === 'opening' ? 'Opening the demo…' : 'Open the demo'}
      </button>
      {(step || problem) && (
        // Takes no room until one of the two has something to say, so the buttons stay where they are.
        <div className={cn('basis-full [&:not(:has(p))]:hidden', noteClassName)}>
          <WakingNotice pending={step !== null} className="text-inherit" />
          <FormError className="border-current">{problem}</FormError>
        </div>
      )}
    </>
  )
}
