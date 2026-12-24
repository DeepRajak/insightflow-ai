'use client'

import { useEffect, useState } from 'react'

/** What can truthfully be said at this point. The server does not report steps, so none are claimed. */
function words(seconds: number): string {
  if (seconds < 12) return 'Writing a query for this, running it on your rows, and checking the figures.'
  if (seconds < 30) return 'Still working. Most answers take under 10 seconds, but a query that has to be corrected takes longer.'
  return 'This is slow. The server may have been asleep, or the AI service is busy. You can keep waiting or stop.'
}

/** Not announced to screen readers: the chat has one place for that, and a counter would never stop talking. */
export function ThinkingIndicator({ since }: { since: number }) {
  const [now, setNow] = useState(since)
  useEffect(() => {
    setNow(Date.now())
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [since])
  const seconds = Math.max(0, Math.floor((now - since) / 1000))
  return (
    <div className="min-h-40 border border-ink/25 bg-paper-card p-5 sm:p-7">
      <div className="flex items-baseline justify-between gap-6">
        <p className="max-w-xl leading-relaxed text-ink-mute">{words(seconds)}</p>
        <p className="tabular shrink-0 text-sm text-ink-mute">{seconds} s</p>
      </div>
      <div aria-hidden className="mt-5 space-y-3 motion-safe:animate-pulse">
        <div className="h-4 w-4/5 bg-ink/10" />
        <div className="h-4 w-1/2 bg-ink/10" />
      </div>
    </div>
  )
}
