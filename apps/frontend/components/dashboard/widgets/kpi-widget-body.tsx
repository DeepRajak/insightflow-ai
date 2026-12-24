'use client'

import type { ReactNode } from 'react'

import { ChartRenderer } from '@/components/charts/chart-renderer'
import { Sparkline } from '@/components/charts/sparkline'
import { action } from '@/components/shared/action'
import type { DashboardFigure } from '@/lib/api'
import { cn, formatChange, formatMeasure } from '@/lib/utils'
import { ownDate } from '../dates'
import type { FigureWidget } from '../types'
import { WidgetFoot, WidgetProblem } from './widget-card'

const CHANGE = 'tabular mt-2 text-sm'
const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1)

export function KpiWidgetBody({
  widget,
  figure,
  asOf,
  columns,
  pending,
  onRetry,
  choose,
}: {
  widget: FigureWidget
  /** How wide it is drawn, out of 12. */
  columns: number
  /** Undefined until the server has sent it, null when the dataset or the measure is gone. */
  figure: DashboardFigure | null | undefined
  /** The date the page gives. */
  asOf: string | null
  pending: boolean
  onRetry?: () => void
  /** A button for editors that points this figure at a measure. */
  choose?: (label: string) => ReactNode
}) {
  if (!widget.config.measure) return <TypedIn config={widget.config} connect={choose?.('Connect it to a measure')} />
  if (figure === undefined) {
    if (pending) return <div className="h-24 animate-pulse bg-ink/5" role="status" aria-label="Loading the figure" />
    return (
      <WidgetProblem action={onRetry && <button type="button" onClick={onRetry} className={action('small')}>Try again</button>}>
        This figure did not load.
      </WidgetProblem>
    )
  }
  if (figure === null) {
    return <WidgetProblem action={choose?.('Choose another measure')}>The data behind this figure is no longer available.</WidgetProblem>
  }

  const points = (figure.series ?? []).filter((p) => p.value != null)
  const grain = figure.grain ?? 'period'
  // From zero there is no percentage, but there is something to compare with.
  const fromZero = (figure.series ?? []).filter((p) => !p.unfinished).at(-2)?.value === 0
  const change = (
    <p className={CHANGE}>
      {figure.change_pct == null && !fromZero ? (
        <span className="text-ink-mute">No earlier {grain} to compare</span>
      ) : (
        <>
          <span className="font-medium">{figure.change_pct == null ? 'From zero' : formatChange(figure.change_pct)}</span>{' '}
          {/* On its own line in a narrow tile, which leaves room for the small line chart beside it. */}
          <span className={cn('text-ink-mute', columns < 4 && 'lg:block')}>{figure.change_pct == null ? 'in' : 'on'} the {grain} before</span>
        </>
      )}
    </p>
  )
  const value = (
    <p className={cn('break-words font-semibold', 'text-2xl', columns < 4 ? 'sm:text-3xl' : 'sm:text-4xl')}>
      {formatMeasure(figure.value, figure.format, figure.currency)}
    </p>
  )
  // Room for the chart beside the number.
  const wide = columns >= 8
  const label = figure.period && capital(figure.period.label)
  const step = capital(grain) // names the axis, so the chart is headed "Revenue by week"
  const foot = (
    <WidgetFoot date={[label, ownDate(figure.as_of, asOf)].filter(Boolean).join('. ')} sql={figure.sql} of={figure.label} />
  )

  if (widget.config.view === 'trend' && points.length > 2) {
    return (
      <>
        <div className={wide ? 'grid items-end gap-x-10 gap-y-5 lg:grid-cols-[13rem_minmax(0,1fr)]' : 'space-y-5'}>
          <div className={wide ? 'self-start' : undefined}>
            {value}
            {change}
          </div>
          <ChartRenderer
            chartType="line"
            chartConfig={{ x_column: step, y_column: figure.label }}
            result={{ columns: [step, figure.label], rows: points.map((p) => [p.period, p.value]) }}
            height={wide ? 220 : 200}
            // Only a plain date is the last day in the data.
            covers={figure.as_of?.length === 10 ? [null, figure.as_of] : null}
            bare
          />
        </div>
        {foot}
      </>
    )
  }
  return (
    <>
      <div className="flex flex-wrap items-end justify-between gap-x-4 gap-y-3">
        <div className="min-w-0">
          {value}
          {change}
        </div>
        <Sparkline points={points} />
      </div>
      {foot}
    </>
  )
}

/** A number from before figures could follow a measure. Nothing checks it, so it says so. */
function TypedIn({ config, connect }: { config: FigureWidget['config']; connect?: ReactNode }) {
  const number = Number(config.value)
  const known = config.value !== '' && config.value != null && Number.isFinite(number)
  return (
    <>
      <p className="break-words text-4xl font-semibold">
        {known ? number.toLocaleString('en-US', { maximumFractionDigits: 2 }) : String(config.value ?? 'n/a')}
        {config.unit && <span className="ml-1.5 text-lg font-normal text-ink-mute">{config.unit}</span>}
      </p>
      {typeof config.delta === 'number' && Number.isFinite(config.delta) && (
        <p className={CHANGE}><span className="font-medium">{formatChange(config.delta)}</span></p>
      )}
      <div className="mt-auto flex flex-wrap items-center justify-between gap-3 pt-4 text-sm text-ink-mute">
        <p>Typed in by hand, so it does not change with the data.</p>
        {connect}
      </div>
    </>
  )
}
