'use client'

import { useState } from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import { motion } from 'framer-motion'
import { ArrowRight, Globe, LayoutDashboard, Loader2, Plus, Trash2 } from 'lucide-react'
import { toast } from 'sonner'

import { useDashboards, useCreateDashboard, useDeleteDashboard } from '@/hooks/use-dashboards'
import { ApiError } from '@/lib/api'
import { relativeTime } from '@/lib/utils'

export default function DashboardsListPage() {
  const router = useRouter()
  const { data: dashboards, isLoading } = useDashboards()
  const create = useCreateDashboard()
  const remove = useDeleteDashboard()
  const [name, setName] = useState('')

  async function createNew() {
    const trimmed = name.trim() || 'Untitled report'
    try {
      const d = await create.mutateAsync({ name: trimmed })
      toast.success('Dashboard created')
      router.push(`/dashboards/${d.id}`)
    } catch (err) {
      toast.error(err instanceof ApiError ? err.message : 'Could not create dashboard')
    }
  }

  return (
    <div className="space-y-10">
      {/* Masthead */}
      <header className="border-b border-foreground/20 pb-6">
        <div>
          <span className="eyebrow">Volume I · Section II</span>
          <h1
            className="mt-2 font-serif text-5xl font-light leading-[0.95] tracking-tightest sm:text-6xl"
            style={{ fontVariationSettings: '"opsz" 144' }}
          >
            The <span className="italic text-vermillion">Dashboards</span>
          </h1>
          <p className="mt-3 max-w-xl font-serif text-base italic leading-relaxed text-muted-foreground">
            Composed pages of charts, KPIs and prose. Pin a query from any conversation to add it
            to a dashboard. Share a dashboard by a public link.
          </p>
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault()
            createNew()
          }}
          className="mt-6 flex gap-2"
        >
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Name your new dashboard…"
            className="flex-1 max-w-md border-0 border-b-2 border-foreground/30 bg-transparent px-0 py-2 font-serif text-lg italic placeholder:text-muted-foreground focus:border-vermillion focus:outline-none focus:ring-0"
          />
          <button
            type="submit"
            disabled={create.isPending}
            className="inline-flex items-center gap-2 border border-foreground bg-foreground px-5 py-2 font-mono text-[10px] uppercase tracking-[0.2em] text-background transition-colors hover:bg-vermillion hover:border-vermillion disabled:opacity-50"
          >
            {create.isPending ? <Loader2 className="h-3 w-3 animate-spin" /> : <Plus className="h-3 w-3" />}
            New dashboard
          </button>
        </form>
      </header>

      {isLoading ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2].map((i) => (
            <div key={i} className="h-48 animate-pulse border border-foreground/10 bg-paper-soft" />
          ))}
        </div>
      ) : !dashboards?.length ? (
        <div className="relative border border-dashed border-foreground/30 bg-paper-soft p-12 text-center">
          <div className="grain pointer-events-none absolute inset-0 opacity-30" />
          <LayoutDashboard className="mx-auto h-10 w-10 text-foreground/30" />
          <h2
            className="mt-4 font-serif text-3xl font-light italic"
            style={{ fontVariationSettings: '"opsz" 144' }}
          >
            No dashboards yet
          </h2>
          <p className="mx-auto mt-2 max-w-md font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
            Create one above to start composing.
          </p>
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {dashboards.map((d, i) => (
            <motion.article
              key={d.id}
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.4, delay: i * 0.04 }}
              className="group relative flex flex-col border border-foreground/20 bg-paper-card transition-all hover:border-vermillion hover:shadow-[4px_4px_0_#0a0a0a]"
            >
              <Link href={`/dashboards/${d.id}`} className="flex-1 p-5">
                <span className="eyebrow">
                  {Array.isArray(d.layout_json) ? d.layout_json.length : 0} widgets ·{' '}
                  {relativeTime(d.updated_at)}
                </span>
                <h2
                  className="mt-2 font-serif text-2xl font-light leading-tight tracking-tightest group-hover:text-vermillion"
                  style={{ fontVariationSettings: '"opsz" 144' }}
                >
                  {d.name}
                </h2>
              </Link>

              <footer className="flex items-center justify-between border-t border-foreground/15 bg-paper px-5 py-3">
                <div className="font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
                  {d.is_public ? (
                    <span className="inline-flex items-center gap-1 text-forest">
                      <Globe className="h-3 w-3" /> public
                    </span>
                  ) : (
                    'private'
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <button
                    onClick={() => {
                      if (confirm(`Delete dashboard "${d.name}"?`)) {
                        remove.mutate(d.id, {
                          onSuccess: () => toast.success('Deleted'),
                          onError: (e) => toast.error(e instanceof ApiError ? e.message : 'Delete failed'),
                        })
                      }
                    }}
                    className="grid h-6 w-6 place-items-center border border-foreground/20 text-muted-foreground hover:border-vermillion hover:bg-vermillion hover:text-paper-card"
                    title="Delete"
                  >
                    <Trash2 className="h-3 w-3" />
                  </button>
                  <Link
                    href={`/dashboards/${d.id}`}
                    className="grid h-6 w-6 place-items-center border border-foreground/20 hover:bg-foreground hover:text-background"
                    title="Open"
                  >
                    <ArrowRight className="h-3 w-3" />
                  </Link>
                </div>
              </footer>
            </motion.article>
          ))}
        </div>
      )}
    </div>
  )
}
