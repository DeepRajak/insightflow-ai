"use client"

import { motion } from "framer-motion"
import { cn } from "@/lib/utils"

// Stylized "front page" product preview — what an AI query result looks like.
// Replaces the 3D blob with something true to the editorial aesthetic.

const REGIONS = [
  { name: "South",  value: 2543, pct: 100 },
  { name: "East",   value: 2158, pct: 85 },
  { name: "West",   value: 573,  pct: 22 },
  { name: "North",  value: 570,  pct: 22 },
]

export function DataPreview({ className }: { className?: string }) {
  return (
    <motion.figure
      initial={{ opacity: 0, y: 24 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.7, delay: 0.3, ease: [0.22, 1, 0.36, 1] }}
      className={cn(
        "relative isolate border border-ink/80 bg-paper-card text-ink shadow-[8px_8px_0_0_hsl(var(--foreground))]",
        className,
      )}
    >
      {/* Masthead bar */}
      <div className="flex items-center justify-between border-b border-ink/80 px-5 py-3">
        <div className="flex items-center gap-3">
          <span className="h-2 w-2 animate-ticker-pulse rounded-full bg-vermillion" />
          <span className="font-mono text-[10px] uppercase tracking-[0.2em] text-ink/70">
            Live · cache hit
          </span>
        </div>
        <span className="font-mono text-[10px] uppercase tracking-[0.2em] text-ink/50">
          Q · 14 sec
        </span>
      </div>

      {/* Question + figure label */}
      <div className="border-b border-ink/15 px-5 py-4">
        <p className="font-mono text-[10px] uppercase tracking-[0.2em] text-ink/60">
          Fig. 01 — Revenue by region, Q3
        </p>
        <p className="mt-1 font-serif text-lg leading-snug text-ink">
          <span className="text-vermillion">›</span>&nbsp;Show total revenue by region.
        </p>
      </div>

      {/* Chart — ink + vermillion horizontal bars */}
      <div className="space-y-3 px-5 py-5">
        {REGIONS.map((r, i) => (
          <motion.div
            key={r.name}
            initial={{ opacity: 0, x: -16 }}
            whileInView={{ opacity: 1, x: 0 }}
            viewport={{ once: true }}
            transition={{ duration: 0.5, delay: 0.1 * i, ease: "easeOut" }}
            className="grid grid-cols-[64px_1fr_72px] items-center gap-3"
          >
            <span className="font-mono text-[11px] uppercase tracking-wider text-ink/70">
              {r.name}
            </span>
            <div className="relative h-6 bg-ink/5">
              <motion.div
                initial={{ width: 0 }}
                whileInView={{ width: `${r.pct}%` }}
                viewport={{ once: true }}
                transition={{ duration: 0.9, delay: 0.15 * i, ease: [0.22, 1, 0.36, 1] }}
                className={cn(
                  "absolute inset-y-0 left-0",
                  i === 0 ? "bg-vermillion" : "bg-ink",
                )}
              />
            </div>
            <span className="tabular text-right font-mono text-[12px] text-ink">
              ${r.value.toLocaleString()}
            </span>
          </motion.div>
        ))}
      </div>

      {/* SQL footer */}
      <div className="border-t border-ink/15 bg-ink/[0.025] px-5 py-3">
        <p className="font-mono text-[10px] uppercase tracking-[0.2em] text-ink/50">
          Generated SQL
        </p>
        <pre className="mt-1.5 overflow-x-auto font-mono text-[11px] leading-relaxed text-ink/80">
{`SELECT region, SUM(revenue) AS total
FROM sales WHERE quarter = 'Q3'
GROUP BY region ORDER BY total DESC;`}
        </pre>
      </div>

      {/* Marginalia — pull tag */}
      <div className="absolute -right-3 top-6 hidden border border-ink bg-vermillion px-2 py-1 font-mono text-[9px] uppercase tracking-[0.15em] text-paper md:block">
        Insight
      </div>
    </motion.figure>
  )
}
