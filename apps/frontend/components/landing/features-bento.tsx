"use client"

import { BarChart3, Database, MessageSquare, ShieldCheck, Sparkles, Zap } from "lucide-react"
import { motion } from "framer-motion"
import { BentoCard, BentoGrid } from "@/components/animated/bento-card"
import { Marquee } from "@/components/animated/marquee"
import { GridPattern } from "@/components/animated/grid-pattern"

const SAMPLE_QUESTIONS = [
  "Show monthly revenue trend",
  "Which products have the highest margin?",
  "Why did churn spike in November?",
  "Compare regions year over year",
  "Predict next month's sign-ups",
  "Find anomalies in checkout funnel",
]

export function FeaturesBentoSection() {
  return (
    <section id="features" className="relative py-24 sm:py-32">
      <div className="container">
        <div className="mx-auto mb-16 max-w-2xl text-center">
          <p className="text-sm font-semibold uppercase tracking-wider text-primary">Features</p>
          <h2 className="mt-3 text-balance text-4xl font-bold tracking-tight sm:text-5xl">
            Everything an analytics team does.
            <br />
            <span className="text-muted-foreground">Without the analytics team.</span>
          </h2>
        </div>

        <BentoGrid className="lg:grid-cols-3 lg:grid-rows-2">
          {/* Big AI Chat card */}
          <BentoCard
            name="Chat with any dataset"
            description="Gemini 2.5 Flash writes safe SQL grounded in an auto-generated semantic layer. Every answer ships with the SQL it ran."
            Icon={MessageSquare}
            href="/register"
            cta="Try it"
            className="lg:col-span-2 lg:row-span-1"
            background={
              <div className="absolute inset-0 [mask-image:linear-gradient(to_top,transparent_30%,black_90%)]">
                <Marquee
                  pauseOnHover
                  className="absolute top-10 [--duration:50s] [--gap:0.75rem]"
                >
                  {SAMPLE_QUESTIONS.map((q) => (
                    <div
                      key={q}
                      className="flex items-center gap-2 whitespace-nowrap rounded-full border border-border bg-card px-4 py-2 text-sm shadow-sm"
                    >
                      <Sparkles className="h-3.5 w-3.5 text-primary" /> {q}
                    </div>
                  ))}
                </Marquee>
              </div>
            }
          />

          {/* Polars */}
          <BentoCard
            name="Polars-fast ingestion"
            description="50 MB CSVs cleaned, schema-inferred, and EDA'd in under 30 seconds. Mixed date formats, nulls — handled."
            Icon={Zap}
            className="lg:col-span-1"
            background={
              <div className="absolute -right-4 -top-4 h-40 w-40 rotate-12 rounded-3xl bg-gradient-to-br from-primary/20 to-fuchsia-500/20 blur-2xl" />
            }
          />

          {/* Insights agent */}
          <BentoCard
            name="Insights find you"
            description="A background agent runs nightly. Z-score anomalies, trend shifts, week-over-week deltas — surfaced before someone asks."
            Icon={Sparkles}
            className="lg:col-span-1"
            background={
              <div className="absolute inset-0 overflow-hidden">
                <div className="absolute left-1/2 top-1/2 h-32 w-32 -translate-x-1/2 -translate-y-1/2 animate-spin-slow rounded-full border border-dashed border-primary/30" />
                <div
                  className="absolute left-1/2 top-1/2 h-20 w-20 -translate-x-1/2 -translate-y-1/2 animate-spin-slow rounded-full border border-dashed border-fuchsia-500/30"
                  style={{ animationDuration: "12s", animationDirection: "reverse" }}
                />
                <div className="absolute left-1/2 top-1/2 h-2 w-2 -translate-x-1/2 -translate-y-1/2 rounded-full bg-primary" />
              </div>
            }
          />

          {/* SQL safety */}
          <BentoCard
            name="SQL-safe by default"
            description="AST-based allowlist (sqlparse). DML/DDL rejected before execution. Fernet-encrypted DB credentials."
            Icon={ShieldCheck}
            className="lg:col-span-1"
            background={<GridPattern width={20} height={20} className="opacity-30" />}
          />

          {/* MCP / Database connectors */}
          <BentoCard
            name="Connect anything"
            description="Postgres, MySQL, REST APIs, CSV, Parquet — plus MCP-ready endpoints so Claude Desktop and Cursor can read your data."
            Icon={Database}
            href="/register"
            cta="View connectors"
            className="lg:col-span-2"
            background={
              <motion.div
                initial={{ opacity: 0 }}
                whileInView={{ opacity: 1 }}
                viewport={{ once: true }}
                className="absolute inset-0 grid grid-cols-6 gap-2 p-6 opacity-50 [mask-image:linear-gradient(to_top,transparent,black)]"
              >
                {Array.from({ length: 24 }).map((_, i) => (
                  <div key={i} className="h-3 rounded-full bg-primary/20" />
                ))}
              </motion.div>
            }
          />
        </BentoGrid>
      </div>
    </section>
  )
}
