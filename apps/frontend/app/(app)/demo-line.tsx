'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { useSyncExternalStore } from 'react'

import { useCurrentUser } from '@/hooks/use-current-user'
import { isDemo } from '@/lib/api'
import { demoEnds } from '@/lib/utils'

const noop = () => () => {}

/** One line under the menu while someone looks around without an account. */
export function DemoLine() {
  const { user, isGuest } = useCurrentUser()
  const pathname = usePathname()
  // This browser knows before the server has answered, so the page below does not move when it does.
  const here = useSyncExternalStore(noop, isDemo, () => false)
  if (user ? !isGuest : !here) return null
  return (
    <div className="border-b border-ink/20">
      <p className="container flex flex-wrap items-baseline gap-x-4 gap-y-0.5 py-2 text-sm text-ink-mute">
        <span>This is a demo with made-up data. It is deleted {demoEnds(user?.ends_at)}.</span>
        {pathname !== '/settings' && (
          <Link href="/settings" className="link py-1 font-medium text-ink">Keep this, create an account</Link>
        )}
      </p>
    </div>
  )
}
