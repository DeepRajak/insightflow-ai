"use client"

import { motion, useScroll, useTransform } from "framer-motion"
import { useRef } from "react"
import { Upload, MessageSquare, BarChart3 } from "lucide-react"
import { cn } from "@/lib/utils"

const STEPS = [
  {
    n: "01",
    icon: Upload,
    title: "Drop your data",
    body: "CSV, Excel, Parquet, Postgres, MySQL. Polars-fast cleaning + auto-EDA in under 30 seconds. KPIs, correlations, and a semantic layer generated for you.",
    accent: "from-primary to-violet-500",
  },
  {
    n: "02",
    icon: MessageSquare,
    title: "Ask in plain English",
    body: "Gemini writes safe SQL grounded in your semantic layer. pgvector caches every question so the second person to ask gets it instantly.",
    accent: "from-violet-500 to-fuchsia-500",
  },
  {
    n: "03",
    icon: BarChart3,
    title: "Decide — with receipts",
    body: "Every answer comes with the SQL it ran, the chart, and a follow-up suggestion. Pin to a dashboard or share a public link.",
    accent: "from-fuchsia-500 to-amber-500",
  },
]

export function HowItWorksSection() {
  const containerRef = useRef<HTMLDivElement>(null)
  const { scrollYProgress } = useScroll({
    target: containerRef,
    offset: ["start end", "end start"],
  })
  const lineHeight = useTransform(scrollYProgress, [0.1, 0.9], ["0%", "100%"])

  return (
    <section id="how-it-works" className="relative py-24 sm:py-32">
      <div className="container">
        <div className="mx-auto mb-16 max-w-2xl text-center">
          <p className="text-sm font-semibold uppercase tracking-wider text-primary">How it works</p>
          <h2 className="mt-3 text-balance text-4xl font-bold tracking-tight sm:text-5xl">
            Three steps. Zero SQL required.
          </h2>
          <p className="mt-4 text-lg text-muted-foreground">
            From raw file to a board-ready insight in the time it takes to write an email.
          </p>
        </div>

        <div ref={containerRef} className="relative">
          {/* Vertical timeline line */}
          <div className="absolute left-[27px] top-2 hidden h-[calc(100%-4rem)] w-px bg-border md:block">
            <motion.div
              style={{ height: lineHeight }}
              className="w-full bg-gradient-to-b from-primary via-violet-500 to-fuchsia-500"
            />
          </div>

          <div className="space-y-12 md:space-y-24">
            {STEPS.map((s, i) => (
              <motion.div
                key={s.n}
                initial={{ opacity: 0, y: 60 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, margin: "-100px" }}
                transition={{ duration: 0.7, ease: [0.22, 1, 0.36, 1] }}
                className="relative grid gap-8 md:grid-cols-[56px_1fr] md:gap-12"
              >
                {/* Icon node */}
                <div className="relative z-10">
                  <div
                    className={cn(
                      "grid h-14 w-14 place-items-center rounded-2xl bg-gradient-to-br shadow-lg",
                      s.accent,
                    )}
                  >
                    <s.icon className="h-6 w-6 text-white" />
                  </div>
                </div>

                <div className="relative rounded-2xl border border-border bg-card/50 p-8 backdrop-blur">
                  <div className="absolute -top-3 right-6 rounded-full border border-border bg-background px-3 py-0.5 font-mono text-xs text-muted-foreground">
                    {s.n}
                  </div>
                  <h3 className="text-2xl font-semibold tracking-tight">{s.title}</h3>
                  <p className="mt-3 text-base leading-relaxed text-muted-foreground">{s.body}</p>
                </div>
              </motion.div>
            ))}
          </div>
        </div>
      </div>
    </section>
  )
}
