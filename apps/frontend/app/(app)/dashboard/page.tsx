'use client'

import Link from 'next/link'
import { motion } from 'framer-motion'
import { ArrowRight, Database, LayoutDashboard, Sparkles } from 'lucide-react'

import { useCurrentUser } from '@/hooks/use-current-user'
import { useDatasets } from '@/hooks/use-datasets'
import { useDashboards } from '@/hooks/use-dashboards'
import { relativeTime } from '@/lib/utils'

export default function DashboardHomePage() {
  const { user } = useCurrentUser()
  const { data: datasets, isLoading: dsLoading } = useDatasets()
  const { data: dashboards, isLoading: dbLoading } = useDashboards()

  const recent = datasets?.slice(0, 4) ?? []
  const recentDashboards = dashboards?.slice(0, 3) ?? []
  const doneDatasets = datasets?.filter((d) => d.eda_status === 'done').length ?? 0

  return (
    <div className="space-y-12">
      {/* Masthead */}
      <header className="border-b border-foreground/20 pb-6">
        <span className="eyebrow">Vol. I · Front Page</span>
        <h1
          className="heading-display mt-2 text-5xl leading-[0.95] tracking-tightest sm:text-6xl"
        >
          Good to see you,{' '}
          <span className="italic text-vermillion">
            {user?.name?.split(' ')[0] ?? 'analyst'}.
          </span>
        </h1>
        <p className="mt-3 max-w-xl font-serif text-base italic leading-relaxed text-muted-foreground">
          Your workspace at a glance. {doneDatasets > 0 ? `${doneDatasets} dataset${doneDatasets !== 1 ? 's' : ''} ready to query.` : 'Upload your first dataset to get started.'}
        </p>
      </header>

      {/* Quick stats strip */}
      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
        {[
          { label: 'Datasets', value: datasets?.length ?? '—', href: '/datasets' },
          { label: 'Dashboards', value: dashboards?.length ?? '—', href: '/dashboards' },
          { label: 'Analysed', value: doneDatasets, href: '/datasets' },
        ].map(({ label, value, href }) => (
          <Link
            key={label}
            href={href}
            className="group border border-foreground/20 bg-paper-card p-5 transition-all hover:border-vermillion"
          >
            <span className="eyebrow block">{label}</span>
            <span
              className="heading-display mt-1 block text-4xl tabular-nums leading-none tracking-tightest group-hover:text-vermillion"
            >
              {value}
            </span>
          </Link>
        ))}
      </div>

      {/* Two column grid */}
      <div className="grid gap-8 lg:grid-cols-2">
        {/* Recent datasets */}
        <section>
          <header className="mb-4 flex items-center justify-between border-b border-foreground/20 pb-2">
            <div className="flex items-center gap-2">
              <Database className="h-3.5 w-3.5 text-vermillion" />
              <span className="eyebrow">Recent datasets</span>
            </div>
            <Link href="/datasets" className="link eyebrow flex items-center gap-1 hover:text-vermillion">
              All <ArrowRight className="h-3 w-3" />
            </Link>
          </header>

          {dsLoading ? (
            <div className="space-y-2">
              {[0, 1, 2].map((i) => (
                <div key={i} className="h-14 animate-pulse border border-foreground/10 bg-paper-soft" />
              ))}
            </div>
          ) : !recent.length ? (
            <div className="border border-dashed border-foreground/20 bg-paper-soft p-8 text-center">
              <Sparkles className="mx-auto h-6 w-6 text-foreground/30" />
              <p className="mt-3 font-serif text-sm italic text-muted-foreground">
                No datasets yet.{' '}
                <Link href="/datasets" className="link hover:text-vermillion">
                  Upload one →
                </Link>
              </p>
            </div>
          ) : (
            <ul className="divide-y divide-foreground/10">
              {recent.map((d, i) => (
                <motion.li
                  key={d.id}
                  initial={{ opacity: 0, x: -6 }}
                  animate={{ opacity: 1, x: 0 }}
                  transition={{ duration: 0.3, delay: i * 0.06 }}
                >
                  <Link
                    href={`/datasets/${d.id}`}
                    className="group flex items-center justify-between gap-3 py-3 transition-colors hover:text-vermillion"
                  >
                    <div className="min-w-0">
                      <p className="truncate font-serif text-base font-light leading-tight">
                        {d.name}
                      </p>
                      <p className="eyebrow mt-0.5 text-muted-foreground">
                        {d.source_type} · {d.row_count?.toLocaleString() ?? '—'} rows ·{' '}
                        {d.eda_status === 'done' ? 'ready' : d.eda_status}
                      </p>
                    </div>
                    <ArrowRight className="h-3.5 w-3.5 shrink-0 opacity-0 transition-opacity group-hover:opacity-100" />
                  </Link>
                </motion.li>
              ))}
            </ul>
          )}
        </section>

        {/* Recent dashboards */}
        <section>
          <header className="mb-4 flex items-center justify-between border-b border-foreground/20 pb-2">
            <div className="flex items-center gap-2">
              <LayoutDashboard className="h-3.5 w-3.5 text-vermillion" />
              <span className="eyebrow">Recent dashboards</span>
            </div>
            <Link href="/dashboards" className="link eyebrow flex items-center gap-1 hover:text-vermillion">
              All <ArrowRight className="h-3 w-3" />
            </Link>
          </header>

          {dbLoading ? (
            <div className="space-y-2">
              {[0, 1].map((i) => (
                <div key={i} className="h-14 animate-pulse border border-foreground/10 bg-paper-soft" />
              ))}
            </div>
          ) : !recentDashboards.length ? (
            <div className="border border-dashed border-foreground/20 bg-paper-soft p-8 text-center">
              <LayoutDashboard className="mx-auto h-6 w-6 text-foreground/30" />
              <p className="mt-3 font-serif text-sm italic text-muted-foreground">
                No dashboards yet.{' '}
                <Link href="/dashboards" className="link hover:text-vermillion">
                  Create one →
                </Link>
              </p>
            </div>
          ) : (
            <ul className="divide-y divide-foreground/10">
              {recentDashboards.map((d, i) => (
                <motion.li
                  key={d.id}
                  initial={{ opacity: 0, x: -6 }}
                  animate={{ opacity: 1, x: 0 }}
                  transition={{ duration: 0.3, delay: i * 0.06 }}
                >
                  <Link
                    href={`/dashboards/${d.id}`}
                    className="group flex items-center justify-between gap-3 py-3 transition-colors hover:text-vermillion"
                  >
                    <div className="min-w-0">
                      <p className="truncate font-serif text-base font-light leading-tight">
                        {d.name}
                      </p>
                      <p className="eyebrow mt-0.5 text-muted-foreground">
                        {Array.isArray(d.layout_json) ? d.layout_json.length : 0} widgets ·{' '}
                        {relativeTime(d.updated_at)}
                      </p>
                    </div>
                    <ArrowRight className="h-3.5 w-3.5 shrink-0 opacity-0 transition-opacity group-hover:opacity-100" />
                  </Link>
                </motion.li>
              ))}
            </ul>
          )}
        </section>
      </div>

      {/* CTA banner */}
      {!datasets?.length && (
        <section className="border-l-2 border-vermillion bg-paper-soft p-6">
          <span className="eyebrow">Getting started</span>
          <h2
            className="heading-section mt-2 text-2xl leading-tight tracking-tightest"
          >
            Upload a dataset to begin your first analysis.
          </h2>
          <Link
            href="/datasets"
            className="mt-4 inline-flex items-center gap-2 border border-foreground bg-foreground px-5 py-2.5 font-mono text-[10px] uppercase tracking-[0.2em] text-background transition-colors hover:bg-vermillion hover:border-vermillion"
          >
            Connect data <ArrowRight className="h-3 w-3" />
          </Link>
        </section>
      )}
    </div>
  )
}
