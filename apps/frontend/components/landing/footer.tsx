import Link from "next/link"
import { Github, Twitter, Mail } from "lucide-react"

const SECTIONS = [
  {
    title: "Publication",
    links: [
      { href: "#analysis", label: "Analysis" },
      { href: "#method", label: "Method" },
      { href: "#voices", label: "Voices" },
      { href: "#subscriptions", label: "Subscriptions" },
    ],
  },
  {
    title: "Resources",
    links: [
      { href: "#", label: "Documentation" },
      { href: "#", label: "MCP guide" },
      { href: "#", label: "Changelog" },
      { href: "#faq", label: "Index of Q&A" },
    ],
  },
  {
    title: "Masthead",
    links: [
      { href: "#", label: "About" },
      { href: "#", label: "Privacy" },
      { href: "#", label: "Terms" },
      { href: "mailto:hello@insightflow.ai", label: "Letters to the editor" },
    ],
  },
]

export function FooterSection() {
  return (
    <footer className="relative border-t border-foreground/20 bg-background">
      <div className="container grid gap-12 py-16 md:grid-cols-12 md:gap-8">
        <div className="md:col-span-4">
          <Link href="/" className="font-serif text-3xl font-medium tracking-tightest">
            Insight<span className="italic text-vermillion">Flow</span>
          </Link>
          <p className="mt-2 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
            A weekly publication for people who ask their data questions.
          </p>
          <p className="mt-6 max-w-sm text-sm italic leading-relaxed text-foreground/70">
            Free forever on the bootstrap profile. Self-host or run on Neon · Upstash · R2 ·
            Gemini AI Studio. No credit card.
          </p>
          <div className="mt-6 flex gap-2">
            {[
              { href: "#", Icon: Github, label: "GitHub" },
              { href: "#", Icon: Twitter, label: "Twitter" },
              { href: "mailto:hello@insightflow.ai", Icon: Mail, label: "Email" },
            ].map(({ href, Icon, label }) => (
              <a
                key={label}
                href={href}
                aria-label={label}
                className="grid h-9 w-9 place-items-center border border-foreground/30 text-foreground/70 transition-colors hover:border-foreground hover:bg-foreground hover:text-background"
              >
                <Icon className="h-4 w-4" />
              </a>
            ))}
          </div>
        </div>

        <div className="grid grid-cols-2 gap-8 md:col-span-8 md:grid-cols-3">
          {SECTIONS.map((s) => (
            <div key={s.title}>
              <h3 className="eyebrow">{s.title}</h3>
              <ul className="mt-4 space-y-2">
                {s.links.map((l) => (
                  <li key={l.label}>
                    <Link href={l.href} className="link text-sm text-foreground/80 hover:text-foreground">
                      {l.label}
                    </Link>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
      </div>

      <div className="border-t border-foreground/20">
        <div className="container flex flex-wrap items-center justify-between gap-2 py-5 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
          <span>© {new Date().getFullYear()} InsightFlow Publishing Co.</span>
          <span className="tabular">
            Vol. I · Nº 01 · MMXXVI — Built with Next.js · FastAPI · Polars · DuckDB · pgvector · Gemini
          </span>
        </div>
      </div>
    </footer>
  )
}
