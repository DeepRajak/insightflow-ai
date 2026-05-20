'use client'

/**
 * Slide-over drawer rendered from the app layout — opens when the bell icon
 * in the masthead is clicked. Driven by useUIStore.
 */
import { AnimatePresence, motion } from 'framer-motion'
import { Bell, X } from 'lucide-react'

import { useInsights } from '@/hooks/use-insights'
import { useUIStore } from '@/store/use-ui-store'
import { InsightCard } from './insight-card'

export function InsightsDrawer() {
  const open = useUIStore((s) => s.insightsDrawerOpen)
  const close = () => useUIStore.getState().setInsightsDrawerOpen(false)
  const { data: insights, isLoading } = useInsights()

  return (
    <AnimatePresence>
      {open && (
        <>
          {/* Backdrop */}
          <motion.button
            type="button"
            onClick={close}
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.2 }}
            className="fixed inset-0 z-40 cursor-default bg-foreground/40"
            aria-label="Close insights"
          />

          {/* Drawer */}
          <motion.aside
            initial={{ x: '100%' }}
            animate={{ x: 0 }}
            exit={{ x: '100%' }}
            transition={{ duration: 0.35, ease: [0.25, 0.46, 0.45, 0.94] }}
            className="fixed inset-y-0 right-0 z-50 flex w-full max-w-md flex-col border-l-2 border-foreground bg-background shadow-[ -8px_0_0_rgba(10,10,10,0.04) ]"
          >
            {/* Header */}
            <header className="flex items-center justify-between border-b-2 border-foreground bg-paper-soft px-5 py-4">
              <div className="flex items-center gap-3">
                <Bell className="h-5 w-5 text-vermillion" />
                <div>
                  <span className="eyebrow">Daily edition</span>
                  <h2
                    className="mt-0.5 font-serif text-2xl font-light italic leading-tight"
                    style={{ fontVariationSettings: '"opsz" 144' }}
                  >
                    Insights
                  </h2>
                </div>
              </div>
              <button
                onClick={close}
                className="grid h-8 w-8 place-items-center border border-foreground/20 hover:bg-foreground hover:text-background"
                aria-label="Close"
              >
                <X className="h-4 w-4" />
              </button>
            </header>

            {/* List */}
            <div className="flex-1 space-y-3 overflow-y-auto p-5">
              {isLoading ? (
                Array.from({ length: 3 }).map((_, i) => (
                  <div key={i} className="h-32 animate-pulse border border-foreground/10 bg-paper-soft" />
                ))
              ) : !insights?.length ? (
                <EmptyDrawer />
              ) : (
                insights.map((i) => <InsightCard key={i.id} insight={i} />)
              )}
            </div>

            {/* Footer */}
            <footer className="border-t border-foreground/15 bg-paper-soft px-5 py-3">
              <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
                Scheduled cron · workspace-scoped · powered by Gemini
              </p>
            </footer>
          </motion.aside>
        </>
      )}
    </AnimatePresence>
  )
}

function EmptyDrawer() {
  return (
    <div className="flex h-full flex-col items-center justify-center gap-3 py-12 text-center">
      <span className="font-serif text-5xl italic text-vermillion/40">¶</span>
      <h3
        className="font-serif text-2xl font-light italic"
        style={{ fontVariationSettings: '"opsz" 144' }}
      >
        All quiet
      </h3>
      <p className="mx-auto max-w-xs font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
        No insights yet. We&apos;ll surface anomalies and trends here as cron runs.
      </p>
    </div>
  )
}
