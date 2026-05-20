"use client"

import Link from "next/link"
import { motion } from "framer-motion"

export function CTASection() {
  return (
    <section className="relative isolate overflow-hidden border-t border-foreground/15 bg-ink py-32 text-paper">
      <div className="grain absolute inset-0 opacity-30 [mix-blend-mode:screen]" />

      <div className="container relative max-w-5xl text-center">
        <span className="eyebrow text-paper/55">Colophon — A closing note</span>

        <motion.h2
          initial={{ opacity: 0, y: 30 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true }}
          transition={{ duration: 0.8, ease: [0.22, 1, 0.36, 1] }}
          className="mt-6 font-serif text-5xl font-light leading-[1.05] tracking-tightest sm:text-7xl md:text-[5.5rem]"
          style={{ fontVariationSettings: '"opsz" 144, "SOFT" 0' }}
        >
          Your data has answers.{" "}
          <br />
          <span className="italic text-vermillion-soft">Stop building dashboards to find them.</span>
        </motion.h2>

        <motion.p
          initial={{ opacity: 0, y: 16 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true }}
          transition={{ duration: 0.6, delay: 0.3 }}
          className="mx-auto mt-10 max-w-2xl text-lg italic leading-relaxed text-paper/65"
        >
          Thirty seconds to sign up. Bring a CSV. We&apos;ll show you something you didn&apos;t
          know about your business — and the SQL we used to find it.
        </motion.p>

        <motion.div
          initial={{ opacity: 0 }}
          whileInView={{ opacity: 1 }}
          viewport={{ once: true }}
          transition={{ duration: 0.6, delay: 0.5 }}
          className="mt-12 flex flex-wrap items-center justify-center gap-x-10 gap-y-4"
        >
          <Link
            href="/register"
            className="group inline-flex items-center gap-2 border border-paper bg-paper px-8 py-4 font-mono text-[12px] uppercase tracking-[0.18em] text-ink transition-colors hover:bg-vermillion hover:border-vermillion hover:text-paper"
          >
            Begin reading
            <span className="transition-transform group-hover:translate-x-1">→</span>
          </Link>
          <Link
            href="/login"
            className="font-mono text-[12px] uppercase tracking-[0.18em] text-paper/75 underline decoration-paper/30 decoration-[1.5px] underline-offset-[6px] transition-colors hover:text-paper hover:decoration-vermillion-soft"
          >
            I already subscribe
          </Link>
        </motion.div>

        <p className="mt-16 font-mono text-[10px] uppercase tracking-[0.18em] text-paper/40">
          Set in Fraunces · Hanken Grotesk · IBM Plex Mono — Vol. I, Nº 01, MMXXVI
        </p>
      </div>
    </section>
  )
}
