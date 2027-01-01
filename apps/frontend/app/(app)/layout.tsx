'use client'

import Link from 'next/link'
import { useRouter, usePathname } from 'next/navigation'
import { useEffect, useRef, useState } from 'react'
import {
  Check,
  ChevronDown,
  Database,
  FileCheck2,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquareText,
  Newspaper,
  Search,
  Settings,
  Target,
  X,
} from 'lucide-react'
import { useQueryClient } from '@tanstack/react-query'

import { getAccessToken, getWorkspaceId, setTokens, setWorkspaceId, signedInAs, signOut } from '@/lib/api'
import { useCurrentUser } from '@/hooks/use-current-user'
import { openWorkspace, useWorkspace } from '@/hooks/use-workspace'
import { useNewFindings } from '@/hooks/use-insights'
import { cn } from '@/lib/utils'
import { WakingNotice } from '@/components/shared/waking'
import { DemoLine } from './demo-line'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'

const NAV = [
  { href: '/dashboard', label: 'Brief', icon: Newspaper },
  { href: '/ask', label: 'Ask', icon: MessageSquareText },
  { href: '/investigations', label: 'Investigations', icon: Search },
  { href: '/documents', label: 'Check a report', icon: FileCheck2 },
  { href: '/goals', label: 'Goals', icon: Target },
  { href: '/datasets', label: 'Datasets', icon: Database },
  { href: '/dashboards', label: 'Dashboards', icon: LayoutDashboard },
]

/** `/dashboard` must not light up on `/dashboards`. */
const isActive = (pathname: string | null, href: string) =>
  pathname === href || Boolean(pathname?.startsWith(`${href}/`))

const FOCUS = 'focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink'

/** How many findings are new. The words are for people who cannot see where it stands. */
function NewCount({ count, className }: { count: number; className?: string }) {
  if (!count) return null
  return (
    <span className={cn('grid h-[1.125rem] min-w-[1.125rem] place-items-center bg-vermillion-ink px-1 text-xs font-semibold text-paper-card', className)}>
      <span aria-hidden>{count > 9 ? '9+' : count}</span>
      <span className="sr-only">, {newFindings(count)}</span>
    </span>
  )
}
const newFindings = (count: number) => `${count} new ${count === 1 ? 'finding' : 'findings'}`

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter()
  const queryClient = useQueryClient()
  const pathname = usePathname()
  const { user, isLoading, isGuest } = useCurrentUser()
  const { all: workspaces, current } = useWorkspace()
  const found = useNewFindings()
  const [menuOpen, setMenuOpen] = useState(false)
  const menuButton = useRef<HTMLButtonElement>(null)

  // The flag cookie let them in, but the session itself is gone from this browser.
  useEffect(() => {
    if (getAccessToken()) return
    setTokens(null, null)
    router.replace(`/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`)
  }, [router])

  // Another tab can sign out, or sign in as someone else. This one must not keep showing the first
  // person's data.
  const shownFor = user?.id
  useEffect(() => {
    function check() {
      if (!getAccessToken()) {
        queryClient.clear()
        window.location.assign('/login')
        return
      }
      const now = signedInAs()
      if (shownFor && now && now !== shownFor) window.location.assign('/dashboard')
    }
    function onFocus() {
      check()
      // A new tab opens in the workspace of the tab it was opened from.
      if (getAccessToken()) setWorkspaceId(getWorkspaceId())
    }
    window.addEventListener('storage', check)
    window.addEventListener('focus', onFocus)
    return () => {
      window.removeEventListener('storage', check)
      window.removeEventListener('focus', onFocus)
    }
  }, [queryClient, shownFor])

  useEffect(() => setMenuOpen(false), [pathname])

  useEffect(() => {
    if (!menuOpen) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Escape') return
      setMenuOpen(false)
      menuButton.current?.focus()
    }
    // Tab goes on into the page, which the open menu covers.
    const onFocusIn = ({ target }: FocusEvent) => {
      if (!(target instanceof Element) || menuButton.current?.closest('header')?.contains(target)) return
      if (target.matches(':focus-visible')) setMenuOpen(false)
    }
    document.addEventListener('keydown', onKey)
    document.addEventListener('focusin', onFocusIn)
    return () => {
      document.removeEventListener('keydown', onKey)
      document.removeEventListener('focusin', onFocusIn)
    }
  }, [menuOpen])

  /** Pressed while the Brief is open: the new findings come onto the page. */
  const freshen = (href: string) => {
    if (href === '/dashboard' && found) void queryClient.invalidateQueries({ queryKey: ['brief'] })
  }

  function leave() {
    signOut()
    // The next person on this browser must not see cached data.
    queryClient.clear()
    router.replace(isGuest ? '/' : '/login')
  }
  const leaveLabel = isGuest ? 'Leave the demo' : 'Sign out'
  // The address of a demo is made up, so nobody needs to see it.
  const signedInLine = isGuest ? 'Demo, without an account' : user?.email

  const initials = (user?.name || user?.email || '?')
    .split(/[\s@]/)
    .filter(Boolean)
    .slice(0, 2)
    .map((s) => s[0]?.toUpperCase())
    .join('')

  return (
    <div className="relative flex min-h-screen flex-col bg-background text-foreground">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-3 focus:z-[60] focus:border focus:border-ink focus:bg-paper-card focus:px-4 focus:py-2 focus:outline focus:outline-2 focus:outline-offset-2 focus:outline-ink"
      >
        Skip to content
      </a>

      <header className="sticky top-0 z-30 border-b-2 border-ink bg-background/95 backdrop-blur">
        <div className="container flex h-16 items-center justify-between gap-6">
          <Link href="/dashboard" className={cn('heading-display inline-flex min-h-10 items-center text-2xl sm:text-3xl', FOCUS)}>
            InsightFlow
          </Link>

          <nav aria-label="Main" className="hidden items-center gap-1 lg:flex">
            {NAV.map(({ href, label }) => {
              const active = isActive(pathname, href)
              return (
                <Link
                  key={href}
                  href={href}
                  onClick={() => freshen(href)}
                  aria-current={active ? 'page' : undefined}
                  className={cn(
                    'inline-flex items-center gap-1.5 whitespace-nowrap border-b-2 px-3 py-2.5 text-sm font-medium transition-colors',
                    FOCUS,
                    active ? 'border-ink text-ink' : 'border-transparent text-ink-mute hover:border-ink/30 hover:text-ink',
                  )}
                >
                  {label}
                  {href === '/dashboard' && <NewCount count={found} />}
                </Link>
              )
            })}
          </nav>

          <div className="flex items-center gap-2">
            <div className="hidden lg:block">
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <button
                    type="button"
                    aria-label="Account menu"
                    className={cn('inline-flex h-10 items-center gap-2 border border-ink/30 px-2 transition-colors hover:border-ink xl:px-3', FOCUS)}
                  >
                    <span className="grid h-6 w-6 place-items-center bg-ink text-xs font-bold text-paper">{initials || '?'}</span>
                    <span className="hidden max-w-40 truncate text-sm xl:inline">
                      {workspaces.length > 1 ? current?.name : user?.name ?? 'You'}
                    </span>
                    <ChevronDown className="h-3 w-3 text-ink-mute" aria-hidden />
                  </button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-64 rounded-none border-ink bg-paper-card shadow-[4px_4px_0_#0A0A0A]">
                  <DropdownMenuLabel className="truncate text-sm font-normal text-ink-mute">{signedInLine ?? 'Account'}</DropdownMenuLabel>
                  <DropdownMenuSeparator />
                  {workspaces.length > 1 && (
                    <>
                      <DropdownMenuLabel className="text-sm font-normal text-ink-mute">Workspaces</DropdownMenuLabel>
                      {workspaces.map((w) => (
                        <DropdownMenuItem key={w.id} className="py-2.5" onClick={() => w.id !== current?.id && openWorkspace(w.id)}>
                          <Check className={cn('h-4 w-4 shrink-0', w.id !== current?.id && 'invisible')} aria-hidden />
                          <span className="truncate">{w.name}</span>
                          {w.id === current?.id && <span className="sr-only">, open now</span>}
                        </DropdownMenuItem>
                      ))}
                      <DropdownMenuSeparator />
                    </>
                  )}
                  <DropdownMenuItem asChild className="py-2.5">
                    <Link href="/settings">
                      <Settings className="h-4 w-4" aria-hidden /> Settings
                    </Link>
                  </DropdownMenuItem>
                  <DropdownMenuItem onClick={leave} className="py-2.5">
                    <LogOut className="h-4 w-4" aria-hidden /> {leaveLabel}
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </div>

            <button
              ref={menuButton}
              type="button"
              onClick={() => setMenuOpen((v) => !v)}
              className={cn('relative grid h-10 w-10 place-items-center border border-ink/30 lg:hidden', FOCUS)}
              aria-label={menuOpen ? 'Close menu' : found ? `Open menu, ${newFindings(found)} in the Brief` : 'Open menu'}
              aria-expanded={menuOpen}
              aria-controls="site-menu"
            >
              {menuOpen ? <X className="h-4 w-4" aria-hidden /> : <Menu className="h-4 w-4" aria-hidden />}
              {!menuOpen && <NewCount count={found} className="absolute -right-1.5 -top-1.5" />}
            </button>
          </div>
        </div>

        {menuOpen && (
          <nav
            id="site-menu"
            aria-label="Main"
            className="max-h-[calc(100dvh-4rem)] overflow-y-auto border-t-2 border-ink bg-paper-card lg:hidden"
          >
            <div className="container flex flex-col py-2">
              {[...NAV, { href: '/settings', label: 'Settings', icon: Settings }].map(({ href, label, icon: Icon }) => {
                const active = isActive(pathname, href)
                return (
                  <Link
                    key={href}
                    href={href}
                    // The page change closes it too, but not when this page is the one already open.
                    onClick={() => {
                      setMenuOpen(false)
                      freshen(href)
                    }}
                    aria-current={active ? 'page' : undefined}
                    className={cn(
                      'flex items-center gap-3 border-b border-l-4 border-b-ink/10 px-3 py-3',
                      FOCUS,
                      active ? 'border-l-ink font-semibold' : 'border-l-transparent',
                    )}
                  >
                    <Icon className="h-4 w-4" aria-hidden />
                    <span className="flex items-center gap-2">{label}{href === '/dashboard' && <NewCount count={found} />}</span>
                  </Link>
                )
              })}
              {workspaces.length > 1 && (
                <label className="flex items-center justify-between gap-4 border-b border-ink/10 px-3 py-2">
                  Workspace
                  <select
                    value={current?.id}
                    onChange={(e) => openWorkspace(e.target.value)}
                    className={cn('h-10 min-w-0 max-w-[60%] border border-ink/40 bg-paper-card px-2', FOCUS)}
                  >
                    {workspaces.map((w) => <option key={w.id} value={w.id}>{w.name}</option>)}
                  </select>
                </label>
              )}
              <button type="button" onClick={leave} className={cn('flex items-center gap-3 border-l-4 border-l-transparent px-3 py-3 text-left', FOCUS)}>
                <LogOut className="h-4 w-4" aria-hidden /> {leaveLabel}
              </button>
              {user && <p className="truncate border-t border-ink/10 px-4 pb-1 pt-3 text-sm text-ink-mute">{signedInLine}</p>}
            </div>
          </nav>
        )}

        {/* Laid over the page, so nothing moves when it appears. */}
        <div className="absolute inset-x-0 top-full">
          <WakingNotice pending={isLoading} className="border-b border-ink/20 bg-paper-card px-6 py-2 text-center text-ink" />
        </div>
      </header>
      <DemoLine />

      {/* A full screen tall, so the footer stays out of sight while a page is still loading. */}
      <main id="main-content" tabIndex={-1} className="container min-h-screen scroll-mt-20 py-8 outline-none md:py-12">
        {children}
      </main>

      <footer className="border-t border-ink/15 py-5">
        <div className="container flex flex-wrap items-center justify-between gap-2 text-sm text-ink-mute">
          <span>InsightFlow</span>
          <span>Every figure comes from a query you can read.</span>
        </div>
      </footer>
    </div>
  )
}
