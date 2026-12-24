import { Check, CircleHelp, Split, X, type LucideIcon } from 'lucide-react'

import type { CheckedFigure, FigureCounts, FigureStatus } from '@/lib/api'
import { formatMeasure } from '@/lib/utils'

type Settled = Exclude<FigureStatus, 'waiting'>

/** Shape and wording carry the result. Red is only for a figure the data disagrees with. */
export const STATUS: Record<Settled, { Icon: LucideIcon; label: string; count: string; mark: string }> = {
  mismatch: { Icon: X, label: 'The data disagrees', count: 'disagree', mark: 'border-vermillion bg-vermillion/10 text-vermillion-ink' },
  depends: { Icon: Split, label: 'Depends how you read it', count: 'depend on the reading', mark: 'border-dashed border-ink' },
  unknown: { Icon: CircleHelp, label: 'Not checked', count: 'not checked', mark: 'border-dotted border-ink/60 text-ink-mute' },
  match: { Icon: Check, label: 'The data agrees', count: 'agree', mark: 'border-ink' },
}

const ORDER = Object.keys(STATUS) as Settled[]

/** A value from the data, written the way the figure in the text is. */
export function inUnit(figure: CheckedFigure, value: number): string {
  if (figure.unit === 'times') return `${formatMeasure(value)}x`
  if (figure.unit === 'percent') return `${value.toFixed(decimals(figure))}%`
  return formatMeasure(value, figure.unit === 'money' ? 'currency' : 'number', figure.currency ?? '')
}

/** As many decimals as the writer used, and at least one. */
export const decimals = (figure: CheckedFigure) => Math.min(2, Math.max(1, /\.(\d+)/.exec(figure.text)?.[1].length ?? 1))

/** What a reading found, by itself. A change says which way it went: "down 12.6%". */
export function found(figure: CheckedFigure, { value, is_change }: CheckedFigure['readings'][number]): string {
  return is_change && value ? `${value > 0 ? 'up' : 'down'} ${inUnit(figure, Math.abs(value))}` : inUnit(figure, value)
}

export function Counts({ counts }: { counts: FigureCounts }) {
  return (
    <span className="flex flex-wrap gap-x-4 gap-y-1">
      {ORDER.filter((k) => counts[k]).map((k) => {
        const { Icon, count } = STATUS[k]
        return (
          <span key={k} className={k === 'mismatch' ? 'inline-flex items-center gap-1.5 font-semibold text-vermillion-ink' : 'inline-flex items-center gap-1.5'}>
            <Icon className="h-3.5 w-3.5" aria-hidden /> {counts[k]} {count}
          </span>
        )
      })}
    </span>
  )
}
