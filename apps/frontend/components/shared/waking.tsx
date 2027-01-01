'use client'

import { useEffect, useState } from 'react'

import { API_URL } from '@/lib/api'
import { cn } from '@/lib/utils'

// The free host stops the server after 15 quiet minutes. Within this time it is surely still up.
const STILL_UP = 10 * 60_000
const GIVE_UP = 90_000

let answeredAt = 0
let knocking: Promise<void> | null = null

async function knock() {
  const started = Date.now()
  while (Date.now() - started < GIVE_UP) {
    try {
      const res = await fetch(`${API_URL}/health/live`, { cache: 'no-store', credentials: 'omit' })
      if (res.status < 500) {
        answeredAt = Date.now()
        return
      }
    } catch {
      // Still starting, or no connection.
    }
    await new Promise((r) => setTimeout(r, 3000))
  }
}

/** Settles once the server answers, or after a minute and a half without an answer. Everyone shares one request. */
export function serverAwake(): Promise<void> {
  if (Date.now() - answeredAt < STILL_UP) return Promise.resolve()
  knocking ??= knock().finally(() => {
    knocking = null
  })
  return knocking
}

/**
 * Wakes the API when a page opens, so it is ready by the time someone needs it. Returns true until the server answers, for `<WakingNotice pending />`.
 */
export function useWakeServer(): boolean {
  const [waiting, setWaiting] = useState(true)
  useEffect(() => {
    if (Date.now() - answeredAt < STILL_UP) {
      setWaiting(false)
      return
    }
    let here = true
    void serverAwake().then(() => here && setWaiting(false))
    return () => {
      here = false
    }
  }, [])
  return waiting
}

/** Says why it is slow, once `pending` has lasted `after` milliseconds. Takes no room until then. */
export function WakingNotice({
  pending,
  after = 4000,
  className,
}: {
  pending: boolean
  after?: number
  className?: string
}) {
  const [slow, setSlow] = useState(false)
  useEffect(() => {
    if (!pending) return
    const timer = setTimeout(() => setSlow(true), after)
    return () => {
      clearTimeout(timer)
      setSlow(false)
    }
  }, [pending, after])
  return (
    <div role="status">
      {slow && (
        <p className={cn('text-sm leading-relaxed text-ink-mute', className)}>
          The free server is waking up. This can take about a minute.
        </p>
      )}
    </div>
  )
}
