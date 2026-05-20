"use client"

import { motion } from "framer-motion"

const VOICES = [
  {
    quote:
      "We killed three internal dashboards in a week. Every PM now just asks InsightFlow before they ask me.",
    by: "Priya R.",
    role: "Head of Growth, fintech",
    side: "left",
  },
  {
    quote: "I haven't written a SQL query in two months. The semantic layer just gets it right.",
    by: "Marcus T.",
    role: "Solo founder, b2b SaaS",
    side: "right",
  },
  {
    quote:
      "The insights agent caught a 22% drop in checkout completion before anyone in product noticed. That alone paid for the year.",
    by: "Ali K.",
    role: "Ops lead, marketplace",
    side: "left",
  },
  {
    quote:
      "Every answer comes with the SQL. That's what makes me trust it enough to forward to the board.",
    by: "Sofia M.",
    role: "VP Analytics, healthtech",
    side: "right",
  },
]

export function VoicesSection() {
  return (
    <section id="voices" className="relative border-t border-foreground/15 py-24 sm:py-32">
      <div className="container max-w-5xl">
        <div className="mb-16 grid items-baseline gap-4 md:grid-cols-12">
          <span className="eyebrow md:col-span-2">Sect. 04 — Voices</span>
          <h2 className="font-serif text-4xl font-light leading-[1.05] tracking-tighter sm:text-5xl md:col-span-10">
            Letters from the{" "}
            <span className="italic text-vermillion">field.</span>
          </h2>
        </div>

        <div className="space-y-16 md:space-y-20">
          {VOICES.map((v, i) => (
            <motion.figure
              key={i}
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, margin: "-80px" }}
              transition={{ duration: 0.6 }}
              className={`grid gap-6 md:grid-cols-12 ${
                v.side === "right" ? "md:ml-auto md:pl-12" : "md:pr-12"
              }`}
            >
              <span className="eyebrow tabular md:col-span-2">Quote {String(i + 1).padStart(2, "0")}</span>
              <blockquote
                className="font-serif text-3xl font-light leading-[1.2] tracking-tighter text-foreground sm:text-4xl md:col-span-10"
                style={{ fontVariationSettings: '"opsz" 144' }}
              >
                <span className="text-vermillion">“</span>
                {v.quote}
                <span className="text-vermillion">”</span>
              </blockquote>
              <figcaption className="font-mono text-[11px] uppercase tracking-[0.18em] text-foreground/75 md:col-span-10 md:col-start-3">
                — {v.by} · <span className="text-foreground/50">{v.role}</span>
              </figcaption>
            </motion.figure>
          ))}
        </div>
      </div>
    </section>
  )
}
