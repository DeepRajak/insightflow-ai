import { BAR, barsThatFit, type Plan } from './plan'
import { fullNumber } from './shared-styles'

/**
 * Bars for named things. It is a real table: the name is never cut to fit an axis, the figure stands
 * beside its bar, and a screen reader gets both.
 */
export default function NameBars({ plan, width, height }: { plan: Plan; width: number; height: number }) {
  const { series, labels, y, data } = plan
  const rows = data.slice(0, barsThatFit(plan, height))
  const figures = data.flatMap((r) => series.map((s) => (r[s.key] as number | null) ?? 0))
  const low = Math.min(0, ...figures)
  const span = Math.max(0, ...figures) - low || 1
  const zero = (-low / span) * 100
  const grouped = series.length > 1
  // The names take the room of the longest one, up to a third, and the bars all the rest.
  const widest = { maxWidth: Math.round(width / 3) }

  return (
    <table className="w-full border-collapse text-sm">
      <caption className="sr-only">{plan.heading}</caption>
      <tbody>
        {rows.map((row) =>
          series.map((s, i) => {
            const value = row[s.key] as number | null
            const size = (Math.abs(value ?? 0) / span) * 100
            const name = labels.full(row.x)
            return (
              <tr key={`${row.x}-${s.key}`} style={{ height: grouped ? BAR.thin : BAR.row }} className={grouped && i === series.length - 1 ? 'border-b-[12px] border-transparent' : undefined}>
                {i === 0 && (
                  <th scope="row" rowSpan={series.length} title={name} className="p-0 pr-4 text-left align-middle font-normal leading-tight">
                    <span className="line-clamp-2 w-max break-words" style={widest}>{name}</span>
                  </th>
                )}
                <td className="relative w-full p-0">
                  {grouped && <span className="sr-only">{s.label}</span>}
                  <span
                    aria-hidden
                    className="absolute top-1/2 block -translate-y-1/2"
                    style={{
                      height: grouped ? 14 : 18,
                      left: `${(value ?? 0) < 0 ? zero - size : zero}%`,
                      width: value ? `max(1px, ${size}%)` : 0,
                      background: s.colour,
                    }}
                  />
                  {low < 0 && <span aria-hidden className="absolute inset-y-0 w-px bg-ink/50" style={{ left: `${zero}%` }} />}
                </td>
                <td className="tabular w-px whitespace-nowrap pl-3 text-right">
                  {value == null ? <span className="text-ink-mute">no figure</span> : fullNumber(value, y)}
                </td>
              </tr>
            )
          }),
        )}
      </tbody>
    </table>
  )
}
