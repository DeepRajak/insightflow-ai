'use client'

import { RunItYourself } from '@/components/investigation/run-it-yourself'
import { decimals, found, STATUS } from '@/components/documents/status'
import type { CheckedFigure } from '@/lib/api'
import { cn } from '@/lib/utils'

/** What was written, what the data says, and the query that says it. */
export function FigurePanel({ figure: f, datasetId }: { figure: CheckedFigure; datasetId: string }) {
  if (f.status === 'waiting') return null
  const { Icon, label } = STATUS[f.status]
  const first = f.readings[0]
  return (
    <div>
      <h2 className={cn('flex items-center gap-2 text-lg font-semibold', f.status === 'mismatch' && 'text-vermillion-ink')}>
        <Icon className="h-4 w-4 shrink-0" aria-hidden /> {label}
      </h2>
      <p className="mt-2 break-words leading-relaxed text-ink-mute">{f.sentence}</p>

      {first ? (
        <>
          <dl className="mt-5 grid grid-cols-2 gap-px border border-ink bg-ink">
            <Cell label="Written" value={f.text} />
            <Cell label="In the data" value={found(f, first)} strong={f.status === 'mismatch'} />
          </dl>
          <p className="mt-4 leading-relaxed">{explain(f)}</p>
          {f.readings.map((r, i) => (
            <section key={i} className="mt-6">
              <h3 className="text-sm font-semibold">
                {f.readings.length > 1 ? (i ? 'It could also mean' : 'Most likely reading') : 'How it was read'}
              </h3>
              <p className="mt-1 leading-relaxed">
                {r.meaning}
                {f.readings.length > 1 && <span className="tabular font-semibold"> {found(f, r)}</span>}
              </p>
              <pre
                tabIndex={0}
                aria-label="The SQL for this reading"
                className="mb-3 mt-3 max-h-56 overflow-auto whitespace-pre-wrap break-words border border-ink bg-ink p-4 font-mono text-xs leading-relaxed text-paper focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
              >
                {r.sql}
              </pre>
              <RunItYourself datasetId={datasetId} sql={r.sql} />
            </section>
          ))}
          <p className="mt-5 text-sm leading-relaxed text-ink-mute">
            The AI wrote this query without seeing the figure. If it read the sentence wrongly, change the query and run
            it yourself.
          </p>
        </>
      ) : (
        <p className="mt-5 text-lg leading-relaxed">{f.reason}</p>
      )}
    </div>
  )
}

function explain(f: CheckedFigure): string {
  if (f.status === 'match') return 'They are the same, at the precision it was written.'
  if (f.status === 'depends') return 'The most likely reading gives a different figure. A second one gives this one. Say in the text which you mean.'
  if (f.wrong_way) return 'The size is right, but it went the other way.'
  const { value, is_change } = f.readings[0]
  if (is_change && f.said && value && Math.sign(value) !== f.said) {
    return `The text says it went ${f.said > 0 ? 'up' : 'down'}. In the data it went ${f.said > 0 ? 'down' : 'up'}.`
  }
  // The sizes are compared without a sign, so below zero "too high" could be the wrong way round.
  if (f.gap_pct == null || (!is_change && value < 0)) return 'The two are different.'
  if (f.unit === 'percent') {
    // Points, because a percentage of a percentage is easy to misread.
    const points = Math.abs(f.value - Math.abs(value)).toFixed(decimals(f))
    return `The text is ${Number(points) ? points : `less than ${1 / 10 ** decimals(f)}`} points too ${f.gap_pct > 0 ? 'high' : 'low'}.`
  }
  const gap = Math.abs(f.gap_pct)
  const size = gap >= 1000 ? 'more than ten times' : gap < 0.1 ? 'by less than 0.1%' : `by ${gap.toFixed(gap < 10 ? 1 : 0)}%`
  return `The text is too ${f.gap_pct > 0 ? 'high' : 'low'}, ${size}.`
}

function Cell({ label, value, strong }: { label: string; value: string; strong?: boolean }) {
  return (
    <div className="min-w-0 bg-paper-card p-4">
      <dt className="text-sm text-ink-mute">{label}</dt>
      <dd className={cn('mt-1 break-words text-2xl font-semibold', strong && 'text-vermillion-ink')}>{value}</dd>
    </div>
  )
}
