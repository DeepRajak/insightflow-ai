"use client"

import Link from "next/link"
import { motion } from "framer-motion"
import { DataPreview } from "@/components/landing/data-preview"
import { cn } from "@/lib/utils"

const ISSUE_LABEL = "Nº 01 · Vol. I · 2026"

export function HeroSection() {
  return (
    <section className="relative isolate overflow-hidden pt-28 md:pt-32">
      {/* Subtle paper grain wash on hero */}
      <div className="grain absolute inset-0" />

      <div className="container relative grid items-center gap-12 pb-16 md:grid-cols-12 md:gap-8 md:pb-24">
        {/* Eyebrow rule */}
        <div className="md:col-span-12">
          <div className="flex items-center gap-4">
            <span className="eyebrow tabular">{ISSUE_LABEL}</span>
            <span className="h-px flex-1 bg-foreground/30" />
            <span className="eyebrow hidden tabular sm:inline">
              An issue on data & dashboards
            </span>
          </div>
        </div>

        {/* Headline — left column */}
        <div className="md:col-span-7">
          <motion.h1
            initial="hidden"
            animate="visible"
            variants={{
              hidden: {},
              visible: { transition: { staggerChildren: 0.05, delayChildren: 0.1 } },
            }}
            className="font-serif text-[clamp(2.75rem,7vw,5.75rem)] font-light leading-[0.95] tracking-tightest text-foreground"
            style={{ fontVariationSettings: '"opsz" 144, "SOFT" 0' }}
          >
            {["The", "answer", "to"].map((w, i) => (
              <RevealWord key={i} word={w} />
            ))}{" "}
            <span className="italic text-vermillion">your data</span>
            <br />
            {["was", "never"].map((w, i) => (
              <RevealWord key={`b-${i}`} word={w} />
            ))}{" "}
            <span className="relative inline-block">
              <span>a dashboard.</span>
              <motion.span
                initial={{ scaleX: 0 }}
                animate={{ scaleX: 1 }}
                transition={{ duration: 0.7, delay: 1.2, ease: "easeOut" }}
                className="absolute inset-x-0 -bottom-1 h-[3px] origin-left bg-vermillion"
              />
            </span>
          </motion.h1>

          <motion.p
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 1.3, duration: 0.6 }}
            className="mt-8 max-w-xl text-lg leading-relaxed text-foreground/75"
          >
            <span className="font-serif text-2xl italic text-foreground">An essay, weekly.</span>{" "}
            Upload a CSV, ask in plain English, get a chart and an insight — with the SQL trail to prove it. Built on Polars, DuckDB, pgvector, and Gemini.
          </motion.p>

          <motion.div
            initial={{ opacity: 0, y: 12 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 1.5, duration: 0.6 }}
            className="mt-10 flex flex-wrap items-center gap-x-8 gap-y-4"
          >
            <Link
              href="/register"
              className="group inline-flex items-center gap-2 border border-foreground bg-foreground px-6 py-3.5 font-mono text-[11px] uppercase tracking-[0.18em] text-background transition-colors hover:bg-vermillion hover:border-vermillion"
            >
              Begin reading
              <span className="transition-transform group-hover:translate-x-1">→</span>
            </Link>
            <Link
              href="#method"
              className="link font-mono text-[11px] uppercase tracking-[0.18em] text-foreground/70 hover:text-foreground"
            >
              Or browse the archive
            </Link>
          </motion.div>

          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ delay: 1.7, duration: 0.6 }}
            className="mt-12 flex items-baseline gap-6 border-t border-foreground/20 pt-4 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground"
          >
            <span>Free forever</span>
            <span>·</span>
            <span>No credit card</span>
            <span>·</span>
            <span className="hidden sm:inline">Run on $0 stack — Neon · Upstash · R2</span>
          </motion.div>
        </div>

        {/* Data preview — right column */}
        <div className="md:col-span-5">
          <DataPreview />
          <p className="mt-4 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
            Fig. 01 — A live answer · cached via pgvector
          </p>
        </div>
      </div>
    </section>
  )
}

function RevealWord({ word }: { word: string }) {
  return (
    <span className="inline-block overflow-hidden">
      <motion.span
        variants={{
          hidden: { y: "100%" },
          visible: { y: 0, transition: { duration: 0.7, ease: [0.22, 1, 0.36, 1] } },
        }}
        className="inline-block"
      >
        {word}
      </motion.span>
      &nbsp;
    </span>
  )
}
