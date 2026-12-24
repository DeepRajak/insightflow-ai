import type { Plan } from './plan'
import { fullNumber, labelsFor, tickNumbers } from './shared-styles'

/** Ink for amounts above zero, blue below. The figure is printed in every cell, so shade is never the only clue. */
function shade(value: number, most: number): { background: string; color: string } {
  const strength = most ? Math.abs(value) / most : 0
  const alpha = 0.05 + strength * 0.8
  return {
    background: value < 0 ? `rgba(47,109,176,${alpha.toFixed(3)})` : `rgba(10,10,10,${alpha.toFixed(3)})`,
    // Where light words begin to read better than dark ones. On the blue they never do.
    color: value > 0 && strength > 0.62 ? '#FFFEFB' : '#0A0A0A',
  }
}

export default function HeatmapChart({ plan }: { plan: Plan }) {
  const { data, series, labels, y } = plan
  const side = labelsFor(series.map((s) => s.label))
  const sides = series.map((s) => side.full(s.label))
  const present = data.flatMap((r) => series.map((s) => r[s.key])).filter((v): v is number => typeof v === 'number')
  const most = Math.max(0, ...present.map(Math.abs))
  const short = tickNumbers(present, y)
  return (
    <div
      role="region"
      aria-label={plan.heading}
      tabIndex={0}
      className="overflow-x-auto focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
    >
      <table className="w-full border-separate border-spacing-0.5 text-xs">
        <thead>
          <tr>
            <td />
            {data.map((c) => (
              <th key={c.x} scope="col" title={labels.full(c.x)} className="min-w-12 px-1 pb-1 text-center font-normal text-ink-mute">
                {labels.short(c.x)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {series.map((s, i) => (
            <tr key={s.key}>
              <th scope="row" title={sides[i]} className="max-w-32 truncate bg-paper-card pr-2 text-right font-normal text-ink-mute sm:sticky sm:left-0">
                {sides[i]}
              </th>
              {data.map((c) => {
                const v = c[s.key]
                return typeof v === 'number' ? (
                  <td key={c.x} title={`${sides[i]}, ${labels.full(c.x)}: ${fullNumber(v, y)}`} className="tabular h-9 px-1 text-center" style={shade(v, most)}>
                    {short(v)}
                  </td>
                ) : (
                  <td key={c.x} className="h-9 border border-dashed border-ink/15 text-center text-ink-mute">
                    <span aria-hidden>–</span><span className="sr-only">no figure</span>
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
