'use client'

import Link from 'next/link'
import { useRouter, usePathname } from 'next/navigation'
import { useEffect, useState } from 'react'
import {
  Bell,
  ChevronDown,
  Database,
  FileText,
  LayoutDashboard,
  LogOut,
  Menu,
  Settings,
  Sparkles,
  X,
} from 'lucide-react'
import { toast } from 'sonner'

import { api, getAccessToken, getRefreshToken, setTokens } from '@/lib/api'
import { useCurrentUser } from '@/hooks/use-current-user'
import { useUnreadInsightsCount } from '@/hooks/use-insights'
import { useUIStore } from '@/store/use-ui-store'
import { cn } from '@/lib/utils'
import { InsightsDrawer } from '@/components/insights'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'

const NAV = [
  { href: '/datasets', label: 'Datasets', icon: Database },
  { href: '/dashboards', label: 'Dashboards', icon: LayoutDashboard },
  { href: '/reports', label: 'Reports', icon: FileText },
  { href: '/settings', label: 'Settings', icon: Settings },
]

const ISSUE_DATE = new Date().toLocaleDateString('en-US', {
  weekday: 'long',
  year: 'numeric',
  month: 'long',
  day: 'numeric',
})

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter()
  const pathname = usePathname()
  const { user } = useCurrentUser()
  const { data: unread } = useUnreadInsightsCount()
  const toggleInsightsDrawer = useUIStore((s) => s.toggleInsightsDrawer)
  const [mobileOpen, setMobileOpen] = useState(false)

  // Client-side auth gate
  useEffect(() => {
    if (typeof window !== 'undefined' && !getAccessToken()) {
      router.replace('/login')
    }
  }, [router])

  function logout() {
    const rt = getRefreshToken()
    if (rt) api.auth.logout(rt).catch(() => {})
    setTokens(null, null)
    toast.success('Signed out')
    router.replace('/login')
  }

  const initials = (user?.name || user?.email || '?')
    .split(/[\s@]/)
    .filter(Boolean)
    .slice(0, 2)
    .map((s) => s[0]?.toUpperCase())
    .join('')

  return (
    <div className="relative flex min-h-screen flex-col bg-background text-foreground">
      {/* ─── Editorial masthead ─── */}
      <header className="sticky top-0 z-30 border-b-2 border-foreground bg-background/95 backdrop-blur">
        {/* Folio strip */}
        <div className="border-b border-foreground/15 bg-paper-soft">
          <div className="container flex h-7 items-center justify-between font-mono text-[10px] uppercase tracking-[0.2em] text-muted-foreground">
            <span className="hidden sm:inline">Vol. I · Nº 01 · {ISSUE_DATE}</span>
            <span className="sm:hidden">{new Date().toLocaleDateString()}</span>
            <span className="hidden md:inline">A weekly publication for people who ask their data questions</span>
            <span className="tabular">{user?.email ?? '—'}</span>
          </div>
        </div>

        {/* Banner */}
        <div className="container flex h-16 items-center justify-between gap-6">
          <Link
            href="/datasets"
            className="flex items-center gap-2 font-serif text-3xl font-light tracking-tightest"
            style={{ fontVariationSettings: '"opsz" 144' }}
          >
            <span className="grid h-7 w-7 place-items-center bg-vermillion text-paper-card">
              <Sparkles className="h-4 w-4" />
            </span>
            Insight<span className="italic text-vermillion">Flow</span>
          </Link>

          {/* Desktop nav */}
          <nav className="hidden items-center gap-1 lg:flex">
            {NAV.map(({ href, label, icon: Icon }) => {
              const active = pathname?.startsWith(href)
              return (
                <Link
                  key={href}
                  href={href}
                  className={cn(
                    'group inline-flex items-center gap-1.5 border-b-2 px-3 py-2 font-mono text-[10px] uppercase tracking-[0.2em] transition-colors',
                    active
                      ? 'border-vermillion text-foreground'
                      : 'border-transparent text-muted-foreground hover:border-foreground/30 hover:text-foreground',
                  )}
                >
                  <Icon className="h-3.5 w-3.5" />
                  {label}
                </Link>
              )
            })}
          </nav>

          <div className="flex items-center gap-2">
            {/* Insights bell with badge */}
            <button
              onClick={toggleInsightsDrawer}
              className="relative grid h-9 w-9 place-items-center border border-foreground/20 transition-colors hover:border-vermillion hover:text-vermillion"
              aria-label="Insights"
            >
              <Bell className="h-4 w-4" />
              {unread && unread.count > 0 && (
                <span className="absolute -right-1.5 -top-1.5 grid h-4 min-w-4 place-items-center bg-vermillion px-1 font-mono text-[9px] font-bold text-paper-card">
                  {unread.count > 9 ? '9+' : unread.count}
                </span>
              )}
            </button>

            {/* User menu (desktop) */}
            <div className="hidden lg:block">
              <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <button className="inline-flex items-center gap-2 border border-foreground/20 px-3 py-1.5 transition-colors hover:border-foreground">
                    <span className="grid h-6 w-6 place-items-center bg-foreground text-[10px] font-bold text-background">
                      {initials || '?'}
                    </span>
                    <span className="hidden font-mono text-[10px] uppercase tracking-[0.18em] xl:inline">
                      {user?.name ?? 'You'}
                    </span>
                    <ChevronDown className="h-3 w-3 text-muted-foreground" />
                  </button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end" className="w-56 rounded-none border-foreground bg-paper-card shadow-[4px_4px_0_#0a0a0a]">
                  <DropdownMenuLabel className="font-mono text-[10px] uppercase tracking-[0.18em]">
                    {user?.email ?? 'Account'}
                  </DropdownMenuLabel>
                  <DropdownMenuItem asChild>
                    <Link href="/settings">
                      <Settings className="h-4 w-4" /> Settings
                    </Link>
                  </DropdownMenuItem>
                  <DropdownMenuSeparator />
                  <DropdownMenuItem onClick={logout} className="text-vermillion focus:text-vermillion">
                    <LogOut className="h-4 w-4" /> Sign out
                  </DropdownMenuItem>
                </DropdownMenuContent>
              </DropdownMenu>
            </div>

            {/* Mobile menu trigger */}
            <button
              onClick={() => setMobileOpen((v) => !v)}
              className="grid h-9 w-9 place-items-center border border-foreground/20 lg:hidden"
              aria-label="Menu"
            >
              {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
            </button>
          </div>
        </div>

        {/* Mobile dropdown */}
        {mobileOpen && (
          <nav className="border-t-2 border-foreground bg-paper-card lg:hidden">
            <div className="container flex flex-col py-2">
              {NAV.map(({ href, label, icon: Icon }) => {
                const active = pathname?.startsWith(href)
                return (
                  <Link
                    key={href}
                    href={href}
                    onClick={() => setMobileOpen(false)}
                    className={cn(
                      'flex items-center gap-3 border-b border-foreground/10 px-1 py-3 font-mono text-[11px] uppercase tracking-[0.2em]',
                      active ? 'text-vermillion' : 'text-foreground',
                    )}
                  >
                    <Icon className="h-4 w-4" /> {label}
                  </Link>
                )
              })}
              <button
                onClick={logout}
                className="flex items-center gap-3 px-1 py-3 font-mono text-[11px] uppercase tracking-[0.2em] text-vermillion"
              >
                <LogOut className="h-4 w-4" /> Sign out
              </button>
            </div>
          </nav>
        )}
      </header>

      {/* ─── Main content area ─── */}
      <main className="container flex-1 py-10">{children}</main>

      {/* ─── Footer folio ─── */}
      <footer className="border-t border-foreground/15 bg-paper-soft py-4">
        <div className="container flex flex-wrap items-center justify-between gap-2 font-mono text-[10px] uppercase tracking-[0.2em] text-muted-foreground">
          <span>© 2026 InsightFlow · Bootstrap Edition</span>
          <span>Powered by Gemini 2.5 Flash · Neon · Upstash · Cloudflare R2</span>
        </div>
      </footer>

      {/* Slide-over insights drawer (controlled by useUIStore) */}
      <InsightsDrawer />
    </div>
  )
}
