"use client"

import { motion } from "framer-motion"
import { cn } from "@/lib/utils"

const ITEMS = [
  {
    fig: "Fig. 02",
    title: "A semantic layer, auto-drafted.",
    body:
      "We parse your columns, detect domain (commerce, ops, finance), and emit YAML measures + dimensions Gemini grounds its SQL in. Edit them as you like; the AI will respect your definitions.",
    accent: true,
    span: "md:col-span-7",
  },
  {
    fig: "Fig. 03",
    title: "AST-checked SQL safety.",
    body:
      "sqlparse allowlist. SELECT and CTEs only — INSERT / UPDATE / DELETE / DDL refused before execution.",
    span: "md:col-span-5",
  },
  {
    fig: "Fig. 04",
    title: "Embedding cache via pgvector.",
    body:
      "Cosine similarity ≤ 0.08 returns the cached chart in under 100 ms. The cheaper you make repeat questions, the more people ask them.",
    span: "md:col-span-5",
  },
  {
    fig: "Fig. 05",
    title: "Insights find you, not the other way around.",
    body:
      "A nightly agent runs z-score anomaly detection and trend regression across every metric in your workspace. The most material moves arrive as a one-line brief.",
    accent: true,
    span: "md:col-span-7",
  },
  {
    fig: "Fig. 06",
    title: "MCP-ready, by default.",
    body:
      "Issue an API key, point Claude Desktop or Cursor at /api/mcp, and your workspace becomes a tool. List datasets, run SQL, fetch insights — all from the agent of your choosing.",
    span: "md:col-span-12",
  },
]

export function CapabilitiesSection() {
  return (
    <section
      id="features"
      className="relative border-t border-foreground/15 bg-paper-soft py-24 dark:bg-secondary sm:py-32"
    >
      <div className="container">
        <div className="mb-16 grid items-baseline gap-4 md:grid-cols-12">
          <span className="eyebrow md:col-span-2">Sect. 03 — Capabilities</span>
          <h2 className="font-serif text-4xl font-light leading-[1.05] tracking-tighter sm:text-5xl md:col-span-10">
            Six things an analytics team does.{" "}
            <span className="italic text-vermillion">All six, without the team.</span>
          </h2>
        </div>

        <div className="grid gap-px bg-foreground/15 md:grid-cols-12">
          {ITEMS.map((it, i) => (
            <motion.article
              key={i}
              initial={{ opacity: 0, y: 20 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, margin: "-50px" }}
              transition={{ duration: 0.5, delay: i * 0.05 }}
              className={cn(
                "group relative flex flex-col gap-4 bg-background p-8 transition-colors hover:bg-paper-card sm:p-10",
                it.span,
                it.accent && "bg-paper-card",
              )}
            >
              <span className="eyebrow tabular">{it.fig}</span>
              <h3
                className={cn(
                  "font-serif text-2xl font-light leading-tight tracking-tighter sm:text-3xl",
                  it.accent && "text-vermillion",
                )}
              >
                {it.title}
              </h3>
              <p className="text-base leading-relaxed text-foreground/75">{it.body}</p>
              <span className="absolute right-6 top-6 font-mono text-[10px] uppercase tracking-[0.18em] text-foreground/30">
                0{i + 1}
              </span>
            </motion.article>
          ))}
        </div>
      </div>
    </section>
  )
}
