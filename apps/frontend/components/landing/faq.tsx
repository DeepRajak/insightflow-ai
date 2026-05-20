"use client"

import { motion } from "framer-motion"
import {
  Accordion, AccordionContent, AccordionItem, AccordionTrigger,
} from "@/components/ui/accordion"

const FAQS = [
  {
    q: "Do you train on my data?",
    a: "No. Your data is never sent to model providers for training. Prompts to Gemini contain your schema and your question — never raw rows beyond the small samples needed to interpret a column.",
  },
  {
    q: "How does the SQL safety work?",
    a: "Every AI-generated query goes through a sqlparse AST allowlist. SELECT and CTEs only — INSERT / UPDATE / DELETE / DDL are rejected before execution. The original query and the parser decision are logged.",
  },
  {
    q: "Can I connect my production database?",
    a: "Yes. Postgres, MySQL, REST APIs supported. Credentials are encrypted with Fernet (per-workspace key). We recommend creating a read-only Postgres user scoped to the analytics schema.",
  },
  {
    q: "What's the free-tier ceiling?",
    a: "200 AI queries / workspace / day to protect Gemini's free-tier quota. 50 MB upload limit. One workspace. No credit card.",
  },
  {
    q: "Why pgvector for caching?",
    a: "When two people ask 'what was revenue last month' worded differently, we want the second one to be free. We embed every question, store it in pgvector, and serve the cached chart for queries within 0.08 cosine distance.",
  },
  {
    q: "Is the MCP server real?",
    a: "Yes. Generate an API key in Settings, point Claude Desktop, Cursor, or any MCP client at /api/mcp, and your workspace becomes a tool — list datasets, run SQL, fetch insights.",
  },
  {
    q: "Can I self-host?",
    a: "Yes. Everything runs on Docker Compose. For production, swap to managed services — we publish a Profile B → A migration guide.",
  },
  {
    q: "What's on the roadmap?",
    a: "Drag-and-drop dashboard canvas, scheduled PDF reports, Snowflake + BigQuery connectors, team RBAC, and a Slack bot you can @ inside any channel.",
  },
]

export function FAQSection() {
  return (
    <section id="faq" className="relative border-t border-foreground/15 py-24 sm:py-32">
      <div className="container grid gap-12 md:grid-cols-12">
        <aside className="md:col-span-4">
          <span className="eyebrow">Sect. 06 — Index</span>
          <h2 className="mt-4 font-serif text-4xl font-light leading-[1.05] tracking-tighter sm:text-5xl">
            Common questions.{" "}
            <span className="italic text-vermillion">Honest answers.</span>
          </h2>
          <p className="mt-6 text-sm italic text-foreground/65">
            Not here? Compose a letter to{" "}
            <a className="link" href="mailto:hello@insightflow.ai">hello@insightflow.ai</a>.
          </p>
        </aside>

        <motion.div
          initial={{ opacity: 0, y: 24 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true }}
          transition={{ duration: 0.6 }}
          className="md:col-span-8"
        >
          <Accordion type="single" collapsible className="border-t border-foreground/15">
            {FAQS.map((f, i) => (
              <AccordionItem key={i} value={`item-${i}`} className="border-foreground/15">
                <AccordionTrigger className="text-left font-serif text-xl font-normal leading-snug">
                  <span className="flex items-baseline gap-4">
                    <span className="eyebrow tabular">Q.{String(i + 1).padStart(2, "0")}</span>
                    {f.q}
                  </span>
                </AccordionTrigger>
                <AccordionContent className="pl-[60px] text-base leading-relaxed text-foreground/75">
                  {f.a}
                </AccordionContent>
              </AccordionItem>
            ))}
          </Accordion>
        </motion.div>
      </div>
    </section>
  )
}
