'use client'

import type { ReactNode } from 'react'

import { ChartRenderer } from '@/components/charts/chart-renderer'
import { action } from '@/components/shared/action'
import type { DashboardWidget } from '@/lib/api'
import { cn } from '@/lib/utils'
import { ownDate } from '../dates'
import { WidgetFoot, WidgetProblem } from './widget-card'

const HEIGHT = 260
const NOTHING = { columns: [], rows: [] }

export function ChartWidgetBody({
  chart,
  asOf,
  pending,
  onRetry,
  remove,
}: {
  /** Undefined until the server has sent it. */
  chart: DashboardWidget | undefined
  /** The date the page gives. */
  asOf: string | null
  pending: boolean
  onRetry?: () => void
  /** A button for editors, shown when the chart cannot come back. */
  remove?: ReactNode
}) {
  if (!chart) {
    if (pending) {
      return <div className="animate-pulse bg-ink/5" style={{ height: HEIGHT }} role="status" aria-label="Loading the chart" />
    }
    return (
      <WidgetProblem action={onRetry && <button type="button" onClick={onRetry} className={action('small')}>Try again</button>}>
        This chart did not load.
      </WidgetProblem>
    )
  }
  if (chart.missing) return <WidgetProblem action={remove}>{"This chart's data was deleted."}</WidgetProblem>
  const result = chart.result_data ?? NOTHING
  return (
    <>
      {/* One row is drawn as figures, as large as the figures beside them. */}
      <div className={cn('min-w-0', result.rows.length === 1 && '[&_dd.text-3xl]:text-4xl [&_dl]:py-0')}>
        <ChartRenderer
          chartType={typeof chart.chart_config?.chart_type === 'string' ? chart.chart_config.chart_type : 'table'}
          chartConfig={chart.chart_config}
          result={result}
          height={HEIGHT}
          covers={chart.covers}
          bare
        />
      </div>
      {/* Under the chart, so charts side by side start at the same height. */}
      {chart.ai_insight && <p className="mt-4 max-w-prose leading-relaxed text-ink-mute">{chart.ai_insight}</p>}
      <WidgetFoot date={ownDate(chart.as_of, asOf)} sql={chart.sql ?? chart.generated_sql} />
    </>
  )
}
