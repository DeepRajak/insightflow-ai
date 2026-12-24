import { boxesThatFit, type Plan } from './plan'
import { columnName, fullNumber, plainDate } from './shared-styles'
import type { ResultData } from './types'

function quantile(sorted: number[], p: number): number {
  const i = (sorted.length - 1) * p
  const low = sorted[Math.floor(i)]
  return low + (sorted[Math.ceil(i)] - low) * (i - Math.floor(i))
}

function spread(values: number[]) {
  const sorted = [...values].sort((a, b) => a - b)
  const [q1, median, q3] = [0.25, 0.5, 0.75].map((p) => quantile(sorted, p))
  const reach = 1.5 * (q3 - q1)
  const usual = sorted.filter((v) => v >= q1 - reach && v <= q3 + reach)
  return { q1, median, q3, low: usual[0], high: usual[usual.length - 1], far: sorted.filter((v) => v < q1 - reach || v > q3 + reach) }
}

/** The usual range of each group: a line for all of it, a box for the middle half, a mark at the median. */
export default function BoxChart({ plan, result, height }: { plan: Plan; result: ResultData; height: number }) {
  const at = (column: string) => result.columns.indexOf(column)
  const groups = new Map<string, number[]>()
  for (const row of result.rows) {
    const value = row[at(plan.y)]
    if (typeof value !== 'number') continue
    const name = plan.x ? plainDate(String(row[at(plan.x)] ?? 'Blank')) : columnName(plan.y)
    groups.set(name, [...(groups.get(name) ?? []), value])
  }
  const boxes = [...groups].map(([name, values]) => ({ name, count: values.length, ...spread(values) }))
  const shown = boxes.slice(0, boxesThatFit(height))
  const all = boxes.flatMap((b) => [b.low, b.high, ...b.far])
  const low = Math.min(...all)
  const span = Math.max(...all) - low || 1
  const place = (v: number) => `${((v - low) / span) * 100}%`
  const write = (v: number) => fullNumber(v, plan.y)

  return (
    <table className="w-full border-collapse text-sm">
      <caption className="sr-only">{plan.heading}</caption>
      <thead className="text-xs text-ink-mute">
        <tr>
          <th scope="col" className="w-[28%] text-left font-normal"><span className="sr-only">Group</span></th>
          <th scope="col" className="font-normal">
            <span className="tabular flex justify-between" aria-hidden><span>{write(low)}</span><span>{write(low + span)}</span></span>
            <span className="sr-only">Usual range</span>
          </th>
          <th scope="col" className="w-px pl-4 text-right font-normal">Median</th>
        </tr>
      </thead>
      <tbody>
        {shown.map((b) => {
          const words = `Usually ${write(b.low)} to ${write(b.high)}, the middle half ${write(b.q1)} to ${write(b.q3)}, from ${b.count} rows${b.far.length ? `, ${b.far.length} far outside` : ''}`
          return (
            <tr key={b.name} className="h-10 border-t border-ink/10">
              <th scope="row" title={b.name} className="max-w-0 truncate pr-3 text-left font-normal">{b.name}</th>
              <td title={words} className="px-1.5">
                <span className="sr-only">{words}</span>
                <span aria-hidden className="relative block h-5">
                  <span className="absolute top-1/2 h-px bg-ink" style={{ left: place(b.low), width: `${((b.high - b.low) / span) * 100}%` }} />
                  <span className="absolute inset-y-0 min-w-px border border-ink bg-paper-soft" style={{ left: place(b.q1), width: `${((b.q3 - b.q1) / span) * 100}%` }} />
                  <span className="absolute inset-y-0 w-0.5 -translate-x-1/2 bg-ink" style={{ left: place(b.median) }} />
                  {b.far.slice(0, 60).map((v, i) => (
                    <span key={i} className="absolute top-1/2 h-1 w-1 -translate-x-1/2 -translate-y-1/2 bg-ink/50" style={{ left: place(v) }} />
                  ))}
                </span>
              </td>
              <td className="tabular pl-4 text-right">{write(b.median)}</td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}
