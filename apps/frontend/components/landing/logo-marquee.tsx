import { Marquee } from "@/components/animated/marquee"

const STACK = [
  "Polars",
  "DuckDB",
  "FastAPI",
  "Postgres",
  "pgvector",
  "Gemini",
  "Next.js",
  "Recharts",
  "Neon",
  "Upstash",
  "Cloudflare R2",
  "MCP",
  "shadcn/ui",
  "Tailwind",
]

export function LogoMarqueeSection() {
  return (
    <section className="border-y border-border/40 bg-card/30 py-12">
      <div className="container">
        <p className="mb-6 text-center text-xs font-medium uppercase tracking-wider text-muted-foreground">
          Built on the best of the modern data stack
        </p>
        <div className="relative">
          <Marquee className="[--duration:30s]" pauseOnHover>
            {STACK.map((name) => (
              <div
                key={name}
                className="mx-2 flex items-center gap-2 whitespace-nowrap rounded-full border border-border bg-card/50 px-5 py-2 text-sm font-medium text-muted-foreground backdrop-blur transition-colors hover:border-primary/40 hover:text-foreground"
              >
                <span className="h-1.5 w-1.5 rounded-full bg-primary/60" />
                {name}
              </div>
            ))}
          </Marquee>
          <div className="pointer-events-none absolute inset-y-0 left-0 w-24 bg-gradient-to-r from-background to-transparent" />
          <div className="pointer-events-none absolute inset-y-0 right-0 w-24 bg-gradient-to-l from-background to-transparent" />
        </div>
      </div>
    </section>
  )
}
