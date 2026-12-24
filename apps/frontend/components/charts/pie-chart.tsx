import type { Plan } from './plan'
import { fullNumber, isPercent } from './shared-styles'

const R = 80
const HOLE = 46

function slice(from: number, to: number): string {
  // A slice of the full circle has no ends to draw between, so it stops just short.
  const end = Math.min(to, from + 0.99999)
  const point = (share: number, r: number) => {
    const angle = share * 2 * Math.PI - Math.PI / 2
    return `${(100 + r * Math.cos(angle)).toFixed(2)} ${(100 + r * Math.sin(angle)).toFixed(2)}`
  }
  const large = end - from > 0.5 ? 1 : 0
  return `M${point(from, R)}A${R} ${R} 0 ${large} 1 ${point(end, R)}L${point(end, HOLE)}A${HOLE} ${HOLE} 0 ${large} 0 ${point(from, HOLE)}Z`
}

/** At most five parts of one whole. The list beside it is in the same order and carries the figures. */
export default function PieChart({ plan, height }: { plan: Plan; height: number }) {
  const value = new Map(plan.data.map((r) => [String(r.x), r.s0 as number]))
  const total = plan.series.reduce((sum, s) => sum + (value.get(s.key) ?? 0), 0)
  let at = 0
  const parts = plan.series.map((s) => {
    const v = value.get(s.key) ?? 0
    const from = at
    at += v / total
    return { ...s, value: v, share: (v / total) * 100, path: slice(from, at) }
  })
  return (
    <div className="flex flex-col items-center gap-x-8 gap-y-4 sm:flex-row">
      <svg viewBox="18 18 164 164" aria-hidden className="w-full shrink-0 sm:w-auto" style={{ height: Math.min(220, height) }}>
        {parts.map((p) => <path key={p.key} d={p.path} fill={p.colour} stroke="#FFFEFB" strokeWidth={2} />)}
      </svg>
      <table className="w-full max-w-md border-collapse text-sm">
        <caption className="sr-only">{plan.heading}</caption>
        <tbody>
          {parts.map((p) => (
            <tr key={p.key} className="border-b border-ink/15 last:border-0">
              <th scope="row" className="py-2 pr-3 text-left font-normal">
                <span className="flex items-baseline gap-2.5">
                  <span aria-hidden className="h-3 w-3 shrink-0 translate-y-0.5" style={{ background: p.colour }} />
                  <span className="break-words">{p.label}</span>
                </span>
              </th>
              <td className="tabular py-2 text-right font-medium">{p.share.toLocaleString('en-US', { maximumFractionDigits: 1 })}%</td>
              {!isPercent(plan.y) && <td className="tabular py-2 pl-4 text-right text-ink-mute">{fullNumber(p.value, plan.y)}</td>}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
