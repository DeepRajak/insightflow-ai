"use client"

import Link from "next/link"
import { motion } from "framer-motion"
import { cn } from "@/lib/utils"

const TIERS = [
  {
    n: "I",
    name: "Free",
    price: "0",
    cadence: "forever",
    desc: "For solo founders, indie hackers, learning.",
    features: [
      "200 AI queries / day",
      "50 MB upload limit",
      "1 workspace",
      "Public dashboards",
      "Gemini Flash 2.5",
      "Community support",
    ],
    cta: "Begin reading",
    href: "/register",
  },
  {
    n: "II",
    name: "Pro",
    price: "19",
    cadence: "/seat · month",
    desc: "For teams that need more horsepower, security, and reach.",
    features: [
      "Unlimited AI queries",
      "500 MB upload limit",
      "Unlimited workspaces",
      "Private dashboards + RBAC",
      "Claude Sonnet + Gemini routing",
      "Email + Slack support",
      "API keys + MCP server",
    ],
    cta: "Start 14-day trial",
    href: "/register?plan=pro",
    featured: true,
  },
  {
    n: "III",
    name: "Enterprise",
    price: "—",
    cadence: "custom",
    desc: "For orgs with compliance, SSO, and data-residency needs.",
    features: [
      "Everything in Pro",
      "SSO / SAML",
      "On-prem deployment",
      "Custom data residency",
      "Dedicated AI capacity",
      "SLA + 24/7 support",
    ],
    cta: "Compose a letter",
    href: "mailto:sales@insightflow.ai",
  },
]

export function PricingSection() {
  return (
    <section id="subscriptions" className="relative border-t border-foreground/15 bg-paper-soft py-24 dark:bg-secondary sm:py-32">
      <div className="container">
        <div className="mb-16 grid items-baseline gap-4 md:grid-cols-12">
          <span className="eyebrow md:col-span-2">Sect. 05 — Subscriptions</span>
          <h2 className="font-serif text-4xl font-light leading-[1.05] tracking-tighter sm:text-5xl md:col-span-10">
            Free forever.{" "}
            <span className="italic text-vermillion">Pay only when it pays you back.</span>
          </h2>
        </div>

        <div className="grid gap-px border border-foreground bg-foreground md:grid-cols-3">
          {TIERS.map((t, i) => (
            <motion.div
              key={t.n}
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.5, delay: i * 0.1 }}
              className={cn(
                "relative flex flex-col bg-background p-8 sm:p-10",
                t.featured && "bg-paper-card md:-translate-y-3 md:shadow-[0_0_0_2px_hsl(var(--primary))]",
              )}
            >
              {t.featured && (
                <span className="absolute -top-3 left-1/2 -translate-x-1/2 bg-vermillion px-3 py-1 font-mono text-[10px] uppercase tracking-[0.18em] text-paper">
                  Recommended
                </span>
              )}
              <div className="flex items-baseline justify-between border-b border-foreground/15 pb-4">
                <span className="font-serif text-3xl text-foreground italic">Nº {t.n}</span>
                <span className="font-mono text-[11px] uppercase tracking-[0.18em] text-foreground/65">
                  {t.name}
                </span>
              </div>
              <div className="mt-6 flex items-baseline gap-1">
                <span
                  className="font-serif text-6xl font-light leading-none tracking-tightest tabular sm:text-7xl"
                  style={{ fontVariationSettings: '"opsz" 144' }}
                >
                  {t.price !== "—" && <span className="text-vermillion">$</span>}
                  {t.price}
                </span>
                <span className="text-sm italic text-foreground/60">{t.cadence}</span>
              </div>
              <p className="mt-4 text-sm italic leading-relaxed text-foreground/70">{t.desc}</p>

              <Link
                href={t.href}
                className={cn(
                  "mt-6 inline-flex items-center justify-between gap-2 border border-foreground px-4 py-3 font-mono text-[11px] uppercase tracking-[0.18em] transition-colors",
                  t.featured
                    ? "bg-foreground text-background hover:bg-vermillion hover:border-vermillion"
                    : "hover:bg-foreground hover:text-background",
                )}
              >
                {t.cta} <span>→</span>
              </Link>

              <ul className="mt-8 space-y-2 border-t border-foreground/15 pt-6">
                {t.features.map((f) => (
                  <li key={f} className="flex items-start gap-3 text-sm text-foreground/80">
                    <span className="mt-2 h-px w-3 shrink-0 bg-foreground/40" />
                    {f}
                  </li>
                ))}
              </ul>
            </motion.div>
          ))}
        </div>
      </div>
    </section>
  )
}
