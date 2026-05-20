"use client"

import { Marquee } from "@/components/animated/marquee"
import { Avatar, AvatarFallback } from "@/components/ui/avatar"
import { Card } from "@/components/ui/card"

const TESTIMONIALS = [
  {
    name: "Priya R.",
    role: "Head of Growth",
    body: "We killed three internal dashboards in a week. Every PM now just asks InsightFlow.",
    init: "PR",
  },
  {
    name: "Marcus T.",
    role: "Solo founder",
    body: "I haven't written a SQL query in two months. The semantic layer just gets it right.",
    init: "MT",
  },
  {
    name: "Yuki S.",
    role: "Data engineer",
    body: "Finally a tool I can hand to non-technical teammates without fearing a fivetran-sized bill.",
    init: "YS",
  },
  {
    name: "Ali K.",
    role: "Ops lead",
    body: "The insights agent caught a 22% drop in checkout completion before anyone in product noticed.",
    init: "AK",
  },
  {
    name: "Sofia M.",
    role: "VP Analytics",
    body: "The fact that every answer comes with the SQL means I trust it. That's huge.",
    init: "SM",
  },
  {
    name: "Diego F.",
    role: "Indie hacker",
    body: "$0/month, drag-drop my Stripe CSV, ask 'what's my MRR trajectory'. Done.",
    init: "DF",
  },
]

function TCard({ t }: { t: (typeof TESTIMONIALS)[number] }) {
  return (
    <Card className="mx-2 w-[340px] shrink-0 border-border bg-card/60 p-6 backdrop-blur transition-all hover:border-primary/30">
      <p className="text-sm leading-relaxed">&ldquo;{t.body}&rdquo;</p>
      <div className="mt-4 flex items-center gap-3">
        <Avatar>
          <AvatarFallback>{t.init}</AvatarFallback>
        </Avatar>
        <div>
          <div className="text-sm font-medium">{t.name}</div>
          <div className="text-xs text-muted-foreground">{t.role}</div>
        </div>
      </div>
    </Card>
  )
}

export function TestimonialsSection() {
  const first = TESTIMONIALS.slice(0, 3)
  const second = TESTIMONIALS.slice(3)
  return (
    <section className="py-24">
      <div className="container">
        <div className="mx-auto mb-12 max-w-2xl text-center">
          <p className="text-sm font-semibold uppercase tracking-wider text-primary">Loved by data folks</p>
          <h2 className="mt-3 text-balance text-4xl font-bold tracking-tight sm:text-5xl">
            What early users are saying.
          </h2>
        </div>

        <div className="relative">
          <Marquee pauseOnHover className="[--duration:35s]">
            {first.map((t) => (
              <TCard key={t.name} t={t} />
            ))}
          </Marquee>
          <Marquee reverse pauseOnHover className="mt-2 [--duration:40s]">
            {second.map((t) => (
              <TCard key={t.name} t={t} />
            ))}
          </Marquee>
          <div className="pointer-events-none absolute inset-y-0 left-0 w-24 bg-gradient-to-r from-background to-transparent" />
          <div className="pointer-events-none absolute inset-y-0 right-0 w-24 bg-gradient-to-l from-background to-transparent" />
        </div>
      </div>
    </section>
  )
}
