"use client"

import { motion } from "framer-motion"

const STEPS = [
  {
    n: "I",
    label: "Ingestion",
    title: "Drop your data. We treat it like a manuscript.",
    body:
      "Polars-fast cleaning, schema inference, and an EDA report in under thirty seconds. We detect dates, normalise nulls, sample distributions, and emit a semantic layer of measures and dimensions before you've finished your coffee. Nothing leaves your workspace.",
    margin: "Median time from upload to ready: 14 seconds.",
  },
  {
    n: "II",
    label: "Interrogation",
    title: "Ask the question you'd ask a sharp analyst.",
    body:
      "Gemini 2.5 Flash writes the SQL, grounded in the semantic layer it just generated. Every question is embedded and cached in pgvector, so the second person to ask a near-identical question gets it instantly. The SQL is parsed (AST allowlist) before it runs.",
    margin: "Cache hits cost zero and return in <100 ms.",
  },
  {
    n: "III",
    label: "Insight",
    title: "Decide — with receipts, not vibes.",
    body:
      "Every answer ships with the SQL it ran, the chart it built, and a follow-up suggestion. Pin to a dashboard, share a public link, or expose your workspace as an MCP server so Claude Desktop and Cursor can read it on your behalf.",
    margin: "Insights agent runs nightly and emails the anomalies.",
  },
]

export function MethodSection() {
  return (
    <section id="method" className="relative border-t border-foreground/15 py-24 sm:py-32">
      <div className="container">
        {/* Section masthead */}
        <div className="mb-16 grid items-baseline gap-4 md:grid-cols-12">
          <span className="eyebrow md:col-span-2">Sect. 02 — Method</span>
          <h2 className="font-serif text-4xl font-light leading-[1.05] tracking-tighter text-foreground sm:text-5xl md:col-span-10">
            Three movements,{" "}
            <span className="italic text-vermillion">from raw file to a decision you&apos;d defend in a room.</span>
          </h2>
        </div>

        <div className="space-y-12 md:space-y-20">
          {STEPS.map((s, i) => (
            <motion.article
              key={s.n}
              initial={{ opacity: 0, y: 40 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, margin: "-100px" }}
              transition={{ duration: 0.7, ease: [0.22, 1, 0.36, 1] }}
              className="grid gap-6 border-t border-foreground/15 pt-10 md:grid-cols-12 md:gap-8"
            >
              {/* Roman numeral */}
              <div className="md:col-span-2">
                <div className="flex items-baseline gap-3">
                  <span
                    className="font-serif text-7xl font-light leading-none text-vermillion sm:text-8xl"
                    style={{ fontVariationSettings: '"opsz" 144' }}
                  >
                    {s.n}
                  </span>
                  <span className="eyebrow">Nº 0{i + 1}</span>
                </div>
                <p className="eyebrow mt-3 hidden text-foreground md:block">{s.label}</p>
              </div>

              {/* Body */}
              <div className="md:col-span-7">
                <h3 className="font-serif text-3xl font-light leading-tight tracking-tighter sm:text-4xl">
                  {s.title}
                </h3>
                <p className="dropcap mt-6 text-base leading-relaxed text-foreground/75">
                  {s.body}
                </p>
              </div>

              {/* Marginalia */}
              <aside className="md:col-span-3">
                <div className="border-l-2 border-vermillion pl-4">
                  <p className="eyebrow">Marginalia</p>
                  <p className="mt-2 font-serif text-base italic leading-relaxed text-foreground/80">
                    {s.margin}
                  </p>
                </div>
              </aside>
            </motion.article>
          ))}
        </div>
      </div>
    </section>
  )
}
