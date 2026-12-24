import { TriangleAlert } from 'lucide-react'

import { hasFigure, redIs } from '@/components/brief/series-figure'
import { Lift } from '@/components/motion'
import { SeriesRelief } from '@/components/three/series-relief'
import { isReading } from '@/hooks/use-datasets'
import type { DatasetDetail } from '@/lib/api'
import { cn, formatChange, formatMeasure } from '@/lib/utils'
import { Section } from './section'

type Total = NonNullable<DatasetDetail['kpis']>[number]

// Already in the page header.
const ELSEWHERE = new Set(['Rows', 'Columns', 'Period'])

/** Six, four or fewer, so the grid never ends in a gap. */
function totalsOf(data: DatasetDetail): Total[] {
  const all = (data.kpis ?? []).filter((k) => !ELSEWHERE.has(k.label))
  return all.slice(0, all.length >= 6 ? 6 : 4)
}

/** "2026-05-11" becomes "11 May 2026". */
const longDate = (day: string) =>
  new Date(`${day}T00:00:00Z`).toLocaleDateString('en-GB', { timeZone: 'UTC', day: 'numeric', month: 'long', year: 'numeric' })

/** What the data is about, its totals, and its main figure over time. */
export function Figures({ data }: { data: DatasetDetail }) {
  const totals = totalsOf(data)
  // After a failed load this field holds the reason instead.
  const summary = data.eda_status === 'failed' ? null : data.ai_summary?.replace(/\b\d{4}-\d\d-\d\d\b/g, longDate)
  // On the first load the summary is written last, so its place is held.
  const coming = !summary && isReading(data)
  const metric = data.pulse?.metrics[0]
  const picture = metric && hasFigure(metric.series) ? metric : null
  const notes = data.cleaning_report?.warnings ?? []
  const words = Boolean(summary || coming || totals.length)
  if (!words && !picture && !notes.length) return null

  return (
    <Section id="figures" title="What is in it">
      {(words || picture) && (
        <div className="grid items-start gap-x-14 gap-y-10 lg:grid-cols-12">
          {words && (
            <div className={cn('space-y-7', picture ? 'lg:col-span-7' : 'lg:col-span-12')}>
              {summary && <p className="max-w-[68ch] text-lg leading-relaxed">{summary}</p>}
              {coming && (
                <div className="max-w-[68ch] space-y-3">
                  <p className="sr-only">The summary is still being written.</p>
                  {['w-full', 'w-11/12', 'w-2/3'].map((width) => (
                    <div key={width} className={cn('h-5 animate-pulse bg-ink/10 motion-reduce:animate-none', width)} />
                  ))}
                </div>
              )}
              {totals.length > 0 && <Totals totals={totals} wide={!picture} />}
            </div>
          )}
          {picture && (
            <figure className="lg:col-span-5">
              <SeriesRelief points={picture.series} className="h-44 lg:h-64" />
              <figcaption className="mt-3 border-t border-ink/20 pt-3 text-sm leading-relaxed text-ink-mute">
                {picture.label}, {data.pulse?.period?.label}:{' '}
                <span className="tabular font-semibold text-ink">{formatMeasure(picture.current, picture.format, picture.currency)}</span>
                {data.pulse?.previous_period && (
                  <span className="tabular">, {formatChange(picture.change_pct, picture.previous)} against {data.pulse.previous_period.phrase}</span>
                )}
                .{picture.change_pct ? ` ${redIs(data.pulse?.grain)}` : ''}
              </figcaption>
            </figure>
          )}
        </div>
      )}

      {notes.length > 0 && (
        <div className={cn((words || picture) && 'mt-10')}>
          <h3 className="mb-3 font-semibold">Worth knowing</h3>
          <ul className="space-y-3">
            {notes.map((w, i) => (
              <li key={i} className="flex max-w-3xl gap-3 leading-relaxed">
                <TriangleAlert className="mt-1 h-4 w-4 shrink-0" aria-hidden /> {w}
              </li>
            ))}
          </ul>
        </div>
      )}
    </Section>
  )
}

/** One sheet, divided by lines. */
function Totals({ totals, wide }: { totals: Total[]; wide: boolean }) {
  const n = totals.length
  return (
    <div>
      <Lift angle={16}>
        <dl className={cn(
          'grid gap-px border border-ink bg-ink/20',
          n > 1 && 'grid-cols-2',
          (n === 3 || n === 6) && 'sm:grid-cols-3',
          n === 4 && wide && 'lg:grid-cols-4',
          n === 6 && wide && 'lg:grid-cols-6',
        )}>
          {totals.map((k, i) => (
            <div key={k.label} className={cn('min-w-0 bg-paper-card p-4 sm:p-5', n === 3 && i === 2 && 'col-span-2 sm:col-span-1')}>
              <dt className="text-sm text-ink-mute">{k.label}</dt>
              <dd className="tabular mt-1.5 break-words text-2xl font-semibold">{amount(k)}</dd>
            </div>
          ))}
        </dl>
      </Lift>
      <p className="mt-3 text-sm text-ink-mute">Totals and averages over every row.</p>
    </div>
  )
}

function amount({ value, unit }: Total): string {
  if (typeof value !== 'number') return unit ? `${value} ${unit}` : value
  return formatMeasure(value, unit ? 'currency' : 'number', unit, { compact: Math.abs(value) >= 10_000_000 })
}
