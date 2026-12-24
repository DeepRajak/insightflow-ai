import type { EvidenceItem, SharedInvestigation } from "@/lib/api"
import saved from "@/lib/example-investigation.json"

/**
 * What the landing page quotes from the write-up at /example: its figures, its queries and what they returned.
 * For server components only. The file is large, so the browser gets the few lines that are shown.
 */
const { result } = saved as unknown as SharedInvestigation
const { headline, drivers, drill, checks, evidence } = result

export type FigureKey = "total" | "region" | "product"

export interface Source {
  name: string
  sql: string
  head: string[]
  rows: string[][]
  sum: string
}

const whole = (n: number) => Math.abs(n).toLocaleString("en-US", { maximumFractionDigits: 0 })
const exact = (n: number) => n.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 }).replace("-", "\u2212")

/** The query as it was run. Only the line breaks are added, so it can be read in a narrow panel. */
function fold(sql: string, width = 68): string {
  return sql
    .split("\n")
    .flatMap((line) => {
      if (line.length <= width) return [line]
      const indent = `${line.match(/^ */)![0]}  `
      const out: string[] = []
      let now = ""
      for (const part of line.split(/ (?=(?:AND|OR|FILTER)\b)|(?<=\)) (?=AS\b)/)) {
        if (now && `${now} ${part}`.length > width) {
          out.push(now)
          now = indent + part
        } else now = now ? `${now} ${part}` : part
      }
      return [...out, now]
    })
    .join("\n")
}

function source(id: string, name: string, sum: string): Source {
  const item = evidence.find((e) => e.id === id) as EvidenceItem
  return {
    name,
    sql: fold(item.sql ?? ""),
    head: item.columns,
    rows: item.rows.map((row) => row.map((v) => (typeof v === "number" ? exact(v) : String(v)))),
    sum,
  }
}

const regions = drivers[0]
const products = drill[0]
const segment = (split: typeof regions, name: string) => split.segments.find((s) => s.segment === name)!
const west = segment(regions, "West")
const south = segment(regions, "South")
const pack = segment(products, "Trail Pack")
const pct = (v: number) => `${Math.abs(v).toFixed(1)}%`
const share = `${Math.round((pack.contribution / west.contribution) * 100)}%`

/** The figures the sample write-up is set with, rounded as it rounds them. */
export const FACTS = {
  after: whole(headline.current!),
  before: whole(headline.baseline!),
  fall: pct(headline.change_pct!),
  west: whole(west.contribution),
  south: whole(south.contribution),
  pack: whole(pack.contribution),
  share,
}

/** Results as the database returned them. The write-up rounds, the receipt does not. */
export const SOURCES: Record<FigureKey, Source> = {
  total: source(
    headline.evidence,
    "Revenue, this week and the one before",
    `${exact(headline.current!)} \u2212 ${exact(headline.baseline!)} = ${exact(headline.change)}, which is \u2212${FACTS.fall}`,
  ),
  region: source(
    regions.evidence,
    "Revenue by region",
    `West: ${exact(west.current!)} \u2212 ${exact(west.baseline!)} = ${exact(west.contribution)}`,
  ),
  product: source(
    products.evidence,
    "Revenue by product, West only",
    `Trail Pack: ${exact(Math.abs(pack.contribution))} \u00f7 ${exact(Math.abs(west.contribution))} = ${share} of what West lost`,
  ),
}

const season = checks.find((c) => c.id === "season" && (c.status === "note" || c.status === "unknown"))
const weeks = result.series.filter((p) => p.value != null && !p.unfinished).length

/** The check this sample is too short for. Null until the example records it. */
export const UNANSWERED = season ? { label: season.title, result: `Cannot say, the data covers ${weeks} weeks` } : null
