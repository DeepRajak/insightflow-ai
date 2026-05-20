'use client'

/**
 * Public dashboard view — no auth, no editing.
 *
 * Renders the same widgets as the authenticated builder but read-only,
 * with a small "Powered by InsightFlow" footer link.
 */
import { use } from 'react'
import Link from 'next/link'
import { useQuery } from '@tanstack/react-query'
import { motion } from 'framer-motion'
import { Sparkles } from 'lucide-react'

import { DashboardCanvas, genId, type Widget } from '@/components/dashboard'
import { api } from '@/lib/api'

export default function PublicDashboardPage({
  params,
}: {
  params: Promise<{ slug: string }>
}) {
  const { slug } = use(params)
  const { data, isLoading, error } = useQuery({
    queryKey: ['public-dashboard', slug],
    queryFn: () => api.publicDashboards.get(slug),
  })

  if (isLoading) {
    return (
      <div className="container py-16">
        <div className="h-12 w-1/2 animate-pulse bg-foreground/10" />
        <div className="mt-8 h-96 animate-pulse border border-foreground/10 bg-paper-soft" />
      </div>
    )
  }

  if (error || !data) {
    return (
      <div className="container py-16 text-center">
        <span className="eyebrow">404</span>
        <h1
          className="mt-2 font-serif text-5xl font-light italic"
          style={{ fontVariationSettings: '"opsz" 144' }}
        >
          Dashboard not found
        </h1>
        <p className="mt-3 font-serif text-base italic text-muted-foreground">
          This dashboard may be private or the link may be outdated.
        </p>
        <Link
          href="/"
          className="mt-8 inline-flex items-center gap-2 border border-foreground bg-foreground px-5 py-3 font-mono text-[10px] uppercase tracking-[0.2em] text-background hover:bg-vermillion hover:border-vermillion"
        >
          Visit InsightFlow →
        </Link>
      </div>
    )
  }

  // Hydrate server widget format → local Widget shape with default sizes
  const widgets: Widget[] = (data.widgets ?? []).map((w) => ({
    ...(w as object),
    id: (w as { id?: string }).id ?? genId(),
    size: (w as { size?: number }).size ?? 6,
  })) as Widget[]

  return (
    <div className="min-h-screen bg-background">
      {/* Masthead */}
      <header className="border-b border-foreground/20 bg-paper-soft">
        <div className="container py-8">
          <div className="flex items-center justify-between">
            <Link
              href="/"
              className="flex items-center gap-2 font-serif text-xl font-light tracking-tightest"
              style={{ fontVariationSettings: '"opsz" 144' }}
            >
              <span className="grid h-6 w-6 place-items-center bg-vermillion text-paper-card">
                <Sparkles className="h-3 w-3" />
              </span>
              Insight<span className="italic text-vermillion">Flow</span>
            </Link>
            <span className="eyebrow">Public dashboard</span>
          </div>

          <motion.div
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.4 }}
            className="mt-6"
          >
            <h1
              className="font-serif text-5xl font-light leading-[0.95] tracking-tightest sm:text-6xl"
              style={{ fontVariationSettings: '"opsz" 144' }}
            >
              {data.name}
            </h1>
            <p className="mt-3 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
              {widgets.length} widgets · published {new Date(data.created_at).toLocaleDateString()}
            </p>
          </motion.div>
        </div>
      </header>

      {/* Canvas (read-only) */}
      <main className="container py-10">
        <DashboardCanvas widgets={widgets} onChange={() => {}} editable={false} />
      </main>

      {/* Footer */}
      <footer className="border-t border-foreground/20 bg-paper-soft py-8">
        <div className="container flex flex-wrap items-center justify-between gap-2 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
          <span>Powered by InsightFlow AI — connect, ask, share.</span>
          <Link href="/" className="link text-foreground">
            Build your own →
          </Link>
        </div>
      </footer>
    </div>
  )
}
