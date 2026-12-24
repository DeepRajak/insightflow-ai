import { cn } from '@/lib/utils'
import type { Form, Plan, Series } from './plan'

/** Shapes for scatter groups, in series order, so colour is never the only way to tell them apart. */
export const SHAPES = ['circle', 'square', 'triangle', 'diamond'] as const
const OUTLINE: Record<(typeof SHAPES)[number], string> = {
  circle: 'M6 1.5a4.5 4.5 0 1 0 0 9a4.5 4.5 0 1 0 0-9z', square: 'M2 2h8v8H2z', triangle: 'M6 1.5L11 10.5H1z', diamond: 'M6 0.8L10 6L6 11.2L2 6z',
}

function Mark({ form, series, at }: { form: Form; series: Series; at: number }) {
  if (form === 'scatter') {
    return (
      <svg width={12} height={12} aria-hidden className="shrink-0">
        <path d={OUTLINE[SHAPES[at] ?? 'circle']} fill={series.colour} />
      </svg>
    )
  }
  return <span aria-hidden className={cn('shrink-0', form === 'line' ? 'h-0.5 w-4' : 'h-3 w-3')} style={{ background: series.colour }} />
}

/** Names in the order they are drawn: largest line first, first bar of each group first. */
export function Legend({ plan }: { plan: Plan }) {
  if (plan.series.length < 2) return null
  return (
    <ul className="flex flex-wrap gap-x-5 gap-y-1 text-sm">
      {plan.series.map((s, i) => (
        <li key={s.key} className="flex min-w-0 items-center gap-2">
          <Mark form={plan.form} series={s} at={i} />
          <span className="max-w-60 truncate" title={s.label}>{s.label}</span>
        </li>
      ))}
    </ul>
  )
}
