import type { Pulse } from '@/lib/api'
import { formatMeasure } from '@/lib/utils'

/**
 * Three sentences about the sample shop, written from its own figures. The last one gives the
 * period before as if it were this one, the mistake people make when they reuse a report.
 */
export function exampleText(pulse: Pulse | null): string | null {
  const { period, metrics = [] } = pulse ?? {}
  const usable = metrics.flatMap((m) =>
    m.current != null && m.previous != null && m.change_pct != null
      ? [{ ...m, current: m.current, previous: m.previous, change: m.change_pct }]
      : [],
  )
  if (!period || !usable.length) return null
  const [first, ...others] = usable
  // The one that moved most, so the wrong figure is plainly wrong.
  const wrong = others.sort((a, b) => Math.abs(b.change) - Math.abs(a.change))[0] ?? first
  return [
    `${first.label} ${first.change < 0 ? 'fell' : 'rose'} ${Math.abs(first.change).toFixed(1)}% in ${period.phrase}.`,
    `${first.label} came to ${formatMeasure(first.current, first.format, first.currency)} in ${period.phrase}.`,
    `${wrong.label} came to ${formatMeasure(wrong.previous, wrong.format, wrong.currency)} in ${period.phrase}.`,
  ].join('\n')
}
