'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { useEffect, useRef } from 'react'

import { useWorkspace } from '@/hooks/use-workspace'
import { cn } from '@/lib/utils'

const PAGES = [
  { href: '/settings', label: 'Account' },
  { href: '/settings/team', label: 'Team' },
  { href: '/settings/delivery', label: 'Delivery', admin: true },
  { href: '/settings/activity', label: 'Activity', admin: true },
  { href: '/settings/assistants', label: 'Claude and MCP' },
]

export function SettingsNav() {
  const pathname = usePathname()
  const { canManage } = useWorkspace()
  const nav = useRef<HTMLElement>(null)

  // On a phone the row is wider than the screen. Keep the open tab in sight.
  useEffect(() => {
    nav.current?.querySelector('[aria-current]')?.scrollIntoView({ block: 'nearest', inline: 'center' })
  }, [pathname, canManage])

  return (
    <nav ref={nav} aria-label="Settings" className="-mt-2 flex gap-6 overflow-x-auto border-b border-ink/20 [scrollbar-width:none]">
      {PAGES.filter((p) => !p.admin || canManage).map((p) => {
        const here = pathname === p.href
        return (
          <Link
            key={p.href}
            href={p.href}
            aria-current={here ? 'page' : undefined}
            className={cn(
              '-mb-px whitespace-nowrap border-b-2 py-3 text-sm font-medium focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ink',
              here ? 'border-ink text-ink' : 'border-transparent text-ink-mute hover:text-ink',
            )}
          >
            {p.label}
          </Link>
        )
      })}
    </nav>
  )
}
