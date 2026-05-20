"use client"

import { motion } from "framer-motion"
import { NumberTicker } from "@/components/animated/number-ticker"

const STATS = [
  {
    value: 30,
    suffix: "s",
    label: "Time-to-insight",
    note: "from upload to KPIs + AI summary",
  },
  {
    value: 72,
    suffix: "%",
    label: "Cache hit-rate",
    note: "questions answered by pgvector, free",
  },
  {
    value: 100,
    suffix: "%",
    label: "SQL refused",
    note: "DML / DDL stopped at the AST gate",
  },
  {
    value: 0,
    suffix: "$",
    label: "Monthly cost",
    note: "Profile B free-tier — Neon · Upstash · R2",
    prefix: true,
  },
]

export function StatsSection() {
  return (
    <section className="relative border-y border-foreground/15 bg-paper-soft py-20 dark:bg-secondary">
      <div className="container">
        <div className="mb-12 flex items-baseline justify-between border-b border-foreground/20 pb-4">
          <span className="eyebrow">Tabulation 01</span>
          <span className="eyebrow tabular">As of {new Date().toLocaleDateString("en-US", { month: "short", day: "numeric" })}</span>
        </div>

        <div className="grid gap-12 md:grid-cols-4">
          {STATS.map((s, i) => (
            <motion.div
              key={s.label}
              initial={{ opacity: 0, y: 24 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.5, delay: i * 0.1 }}
              className="border-l border-foreground/15 pl-6 first:border-l-0 first:pl-0 md:border-l"
            >
              <div
                className="font-serif text-6xl font-light leading-none tracking-tightest text-foreground sm:text-7xl"
                style={{ fontVariationSettings: '"opsz" 144' }}
              >
                <span className="tabular">
                  {s.prefix && <span className="text-vermillion">{s.suffix}</span>}
                  <NumberTicker value={s.value} />
                  {!s.prefix && <span className="text-vermillion">{s.suffix}</span>}
                </span>
              </div>
              <p className="mt-4 font-mono text-[10px] uppercase tracking-[0.18em] text-foreground">
                {s.label}
              </p>
              <p className="mt-1 text-sm italic text-foreground/65">{s.note}</p>
            </motion.div>
          ))}
        </div>
      </div>
    </section>
  )
}
