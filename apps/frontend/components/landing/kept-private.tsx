"use client"

import { useRef } from "react"
import { useScrollProgress } from "@/components/motion"
import { cn } from "@/lib/utils"

const ROWS = [
  { name: "Ada Moreau", email: "ada.m@example.com", region: "West", product: "Trail Pack", revenue: "122.00" },
  { name: "Jonas Lind", email: "jonas@example.com", region: "North", product: "Camp Mug", revenue: "28.50" },
  { name: "Priya Nair", email: "p.nair@example.com", region: "West", product: "Rain Shell", revenue: "96.40" },
  { name: "Tom Okafor", email: "tom.o@example.com", region: "South", product: "Wool Socks", revenue: "19.90" },
]
const CELL = "px-3 py-2.5 sm:px-5 md:py-3"
/** Left out where there is little room, so what does reach the AI is still in sight beside what does not. */
const EMAIL = "hidden sm:table-cell"
const PRODUCT = "hidden md:table-cell lg:hidden xl:table-cell"

/** Stand-ins as the program writes them, in alphabetical order of the values (services/privacy.py). */
const standIn = (column: "name" | "email", value: string) => {
  const rank = ROWS.map((r) => r[column]).sort().indexOf(value) + 1
  return `PRIVATE_${column === "name" ? "AA" : "AB"}_AAAA${String.fromCharCode(65 + rank)}`
}

/** Four customer rows. As the reader scrolls, stand-ins slide over the columns the AI never gets. */
export function KeptPrivateSection() {
  const table = useRef<HTMLDivElement>(null)
  useScrollProgress(table, (p) => table.current?.style.setProperty("--p", p.toFixed(4)), { start: [0, 0.85], end: [0.5, 0.5] })

  return (
    <section id="private" className="scroll-mt-16 overflow-x-clip border-t border-ink bg-paper-soft py-16 md:py-24">
      <div className="container grid grid-cols-1 items-center gap-x-14 gap-y-8 lg:grid-cols-12">
        <div className="lg:col-span-5">
          <h2 className="heading-display text-[clamp(2.25rem,4.2vw,3.75rem)]">Private columns stay out of the AI&rsquo;s reach.</h2>
          <p className="mt-5 max-w-[32rem] text-lg leading-relaxed">
            Columns that look like names, emails or phone numbers are marked when you add a file. Check the list before you
            ask a question. The AI works on a copy with stand-ins in those columns.
          </p>
        </div>
        <div className="min-w-0 lg:col-span-7">
          <div ref={table} data-motion className="overflow-x-auto border border-ink bg-paper-card shadow-[8px_8px_0_#0A0A0A] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink" tabIndex={0} role="region" aria-label="Example rows. The AI gets stand-ins in place of names and emails.">
            <table className="w-full text-left">
              <thead>
                <tr className="border-b border-ink text-sm text-ink-mute">
                  <th scope="col" className={cn(CELL, "font-medium")}>Name</th>
                  <th scope="col" className={cn(CELL, EMAIL, "font-medium")}>Email</th>
                  <th scope="col" className={cn(CELL, "font-medium")}>Region</th>
                  <th scope="col" className={cn(CELL, PRODUCT, "font-medium")}>Product</th>
                  <th scope="col" className={cn(CELL, "text-right font-medium")}>Revenue</th>
                </tr>
              </thead>
              <tbody>
                {ROWS.map((r, i) => (
                  <tr key={r.email} className="border-b border-ink/15 last:border-0">
                    <td className={CELL}><Covered text={r.name} by={standIn("name", r.name)} order={i} /></td>
                    <td className={cn(CELL, EMAIL)}><Covered text={r.email} by={standIn("email", r.email)} order={i + 1} /></td>
                    <td className={CELL}>{r.region}</td>
                    <td className={cn(CELL, PRODUCT, "whitespace-nowrap")}>{r.product}</td>
                    <td className={cn(CELL, "tabular text-right")}>{r.revenue}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="mt-5 text-sm text-ink-mute">Made-up customers. This is the copy the AI works on. You see the real names in your answers.</p>
        </div>
      </div>
    </section>
  )
}

function Covered({ text, by, order }: { text: string; by: string; order: number }) {
  return (
    <span className="relative inline-block w-[8.75rem] whitespace-nowrap">
      {text}
      <span
        className="absolute -inset-x-1 inset-y-0 flex items-center overflow-hidden bg-ink px-1 font-mono text-[0.8125rem] text-paper"
        style={{ clipPath: `inset(0 calc(100% * (1 - clamp(0, (var(--p, 1) - ${(order * 0.14).toFixed(2)}) / 0.4, 1))) 0 0)` }}
      >
        <span className="sr-only">, for the AI: </span>
        {by}
      </span>
    </span>
  )
}
