import { Marquee } from "@/components/animated/marquee"
import { cn } from "@/lib/utils"

const ITEMS = [
  { label: "REVENUE", value: "$284,193", delta: "+12.3%", up: true },
  { label: "CHURN", value: "2.4%", delta: "−2.1%", up: true },
  { label: "NEW USERS", value: "1,432", delta: "+8.7%", up: true },
  { label: "MARGIN", value: "62.1%", delta: "+0.4 pp", up: true },
  { label: "QUERIES / DAY", value: "9,841", delta: "+18%", up: true },
  { label: "AVG LATENCY", value: "82 ms", delta: "−6 ms", up: true },
  { label: "CHECKOUT FUNNEL", value: "71.2%", delta: "−1.8%", up: false },
  { label: "MRR", value: "$48.2K", delta: "+5.4%", up: true },
  { label: "DAU / MAU", value: "0.41", delta: "+0.03", up: true },
]

export function KPITicker() {
  return (
    <div
      id="analysis"
      className="relative isolate overflow-hidden border-y border-ink/80 bg-ink text-paper"
    >
      <div className="flex items-stretch">
        <div className="hidden shrink-0 items-center gap-2 border-r border-paper/30 bg-vermillion px-5 sm:flex">
          <span className="h-1.5 w-1.5 animate-ticker-pulse rounded-full bg-paper" />
          <span className="font-mono text-[10px] uppercase tracking-[0.2em] text-paper">
            Live ticker
          </span>
        </div>
        <Marquee className="[--duration:50s] [--gap:0]" pauseOnHover repeat={6}>
          {ITEMS.map((i, idx) => (
            <div
              key={`${i.label}-${idx}`}
              className="flex items-baseline gap-2 border-r border-paper/15 px-5 py-3"
            >
              <span className="font-mono text-[10px] uppercase tracking-[0.18em] text-paper/55">
                {i.label}
              </span>
              <span className="tabular font-mono text-sm font-medium text-paper">{i.value}</span>
              <span
                className={cn(
                  "tabular font-mono text-[11px]",
                  i.up ? "text-emerald-400" : "text-vermillion-soft",
                )}
              >
                {i.delta}
              </span>
            </div>
          ))}
        </Marquee>
      </div>
    </div>
  )
}
