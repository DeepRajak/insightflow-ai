'use client'

/**
 * The one way to draw a result. plan.ts picks a form that suits the rows, then only the code for that
 * form is downloaded. Rows no chart can show honestly come out as a table.
 */
import { usePathname } from 'next/navigation'
import { Component, lazy, Suspense, useMemo, type ComponentType, type ReactNode } from 'react'

import { cn } from '@/lib/utils'
import { ChartShell } from './chart-shell'
import { DataTable } from './data-table'
import { barHeight, barsThatFit, boxesThatFit, planChart, type Plan } from './plan'
import { Legend } from './series'
import { columnName, fullNumber, isCode, labelsFor } from './shared-styles'
import type { ChartConfig, Covers, ResultData } from './types'
import { useWidth } from './use-width'

interface DrawnProps {
  plan: Plan
  result: ResultData
  width: number
  height: number
}

const LOAD = {
  line: () => import('./line-chart'),
  area: () => import('./area-chart'),
  columns: () => import('./bar-chart'),
  histogram: () => import('./histogram-chart'),
  scatter: () => import('./scatter-chart'),
  bars: () => import('./name-bars'),
  pie: () => import('./pie-chart'),
  heatmap: () => import('./heatmap-chart'),
  box: () => import('./box-chart'),
}
const DRAW: Record<keyof typeof LOAD, ComponentType<DrawnProps>> = {
  line: lazy(LOAD.line),
  area: lazy(LOAD.area),
  columns: lazy(LOAD.columns),
  histogram: lazy(LOAD.histogram),
  scatter: lazy(LOAD.scatter),
  bars: lazy(LOAD.bars),
  pie: lazy(LOAD.pie),
  heatmap: lazy(LOAD.heatmap),
  box: lazy(LOAD.box),
}
const ON_AXES = ['line', 'area', 'columns', 'histogram', 'scatter']

/** Fetch the usual forms ahead of time, while an answer is still being worked out. */
export function preloadCharts() {
  void Promise.allSettled([LOAD.line(), LOAD.columns(), LOAD.bars()])
}

interface Props {
  chartType: string
  chartConfig: ChartConfig | null | undefined
  result: ResultData
  height?: number
  /** Leave out the chart's own title, where the page already gives one. */
  bare?: boolean
  /** The first and last day of the data, so a month that is not whole can be marked. */
  covers?: Covers
}

export function ChartRenderer({ chartType, chartConfig, result, height = 280, bare = false, covers }: Props) {
  const page = usePathname()
  const [ref, width] = useWidth<HTMLDivElement>()
  const columns = useMemo(() => result.columns ?? [], [result])
  const rows = useMemo(() => result.rows ?? [], [result])
  const first = covers?.[0] ?? null
  const last = covers?.[1] ?? null
  const plan = useMemo(
    () => planChart(chartType, chartConfig ?? {}, { columns, rows }, page ?? '', [first, last]),
    [chartType, chartConfig, columns, rows, page, first, last],
  )
  const title = bare ? undefined : chartConfig?.title || undefined
  const table = <DataTable rows={rows} columns={columns} maxHeight={Math.max(height, 220)} label={plan.heading || title || 'Result'} />

  let body: ReactNode
  if (!rows.length) {
    body = (
      <p className="grid h-32 place-items-center border border-dashed border-ink/30 px-6 text-center text-sm text-ink-mute">
        No rows came back. The filters in the query may rule everything out.
      </p>
    )
  } else if (plan.form === 'figures') {
    body = <Figures columns={columns} row={rows[0]} />
  } else if (plan.form === 'table') {
    body = (
      <>
        {title && <p className="mb-2 font-medium">{title}</p>}
        {plan.note && <p className="mb-2 text-sm text-ink-mute">{plan.note}</p>}
        {table}
      </>
    )
  } else {
    const Draw = DRAW[plan.form]
    const onAxes = ON_AXES.includes(plan.form)
    body = (
      <ChartShell
        title={title}
        heading={plan.heading}
        note={[plan.note, cut(plan, height)].filter(Boolean).join(' ')}
        legend={plan.form !== 'pie' && plan.form !== 'heatmap' ? <Legend plan={plan} /> : null}
        table={table}
      >
        <DrawnOr instead={<><p className="mb-2 text-sm text-ink-mute">The chart could not be drawn, so here are its figures.</p>{table}</>}>
          <div
            role={onAxes ? 'img' : undefined}
            aria-label={onAxes ? plan.summary : undefined}
            style={onAxes ? { height } : { minHeight: roughHeight(plan, height) }}
          >
            {width > 0 && (
              <Suspense fallback={<div className="animate-pulse bg-ink/5" style={{ height: onAxes ? height : roughHeight(plan, height) }} />}>
                <Draw plan={plan} result={result} width={width} height={height} />
              </Suspense>
            )}
          </div>
        </DrawnOr>
      </ChartShell>
    )
  }
  return <div ref={ref} className="min-w-0">{body}</div>
}

/** How many names there is room for. */
const roomFor = (plan: Plan, height: number) =>
  plan.form === 'bars' ? barsThatFit(plan, height) : plan.form === 'box' ? boxesThatFit(height) : Infinity

/** Says so when there are more names than that. */
function cut(plan: Plan, height: number): string | null {
  const room = roomFor(plan, height)
  return plan.data.length > room ? `The first ${room} of ${plan.data.length}. The table has the rest.` : null
}

/** The finished height, kept from the start so nothing below moves when the drawing arrives. */
function roughHeight(plan: Plan, height: number): number {
  const names = Math.min(plan.data.length, roomFor(plan, height))
  if (plan.form === 'bars') return names * barHeight(plan)
  if (plan.form === 'box') return names * 40 + 18
  if (plan.form === 'heatmap') return plan.series.length * 38 + 28
  const pie = Math.min(220, height)
  // On a phone the list of parts stands under the pie, not beside it.
  return typeof window !== 'undefined' && window.innerWidth < 640 ? pie + 16 + names * 37 : pie
}

/** One row reads better as figures than as a chart with a single bar. */
function Figures({ columns, row }: { columns: string[]; row: unknown[] }) {
  return (
    <dl className="flex flex-wrap gap-x-12 gap-y-5 py-2">
      {columns.map((c, i) => {
        const value = row[i]
        const number = typeof value === 'number' && !isCode(c, [value])
        return (
          <div key={i} className="min-w-0">
            <dt className="text-sm text-ink-mute">{columnName(c)}</dt>
            <dd className={cn('heading-display mt-1 break-words', String(value).length > 24 ? 'text-xl' : 'text-3xl')}>
              {number ? fullNumber(value, c) : value == null ? 'Blank' : labelsFor([value]).full(value)}
            </dd>
          </div>
        )
      })}
    </dl>
  )
}

/** A chart that fails, or whose code does not arrive, must not take the page with it. */
class DrawnOr extends Component<{ instead: ReactNode; children: ReactNode }, { failed: boolean }> {
  state = { failed: false }
  static getDerivedStateFromError() {
    return { failed: true }
  }
  render() {
    return this.state.failed ? this.props.instead : this.props.children
  }
}
