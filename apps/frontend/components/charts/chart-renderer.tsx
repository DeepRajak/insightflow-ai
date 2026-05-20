'use client'

/**
 * ChartRenderer — single entry-point for ALL chart rendering across the app.
 *
 * Dispatches on chart_type from the AI service. Always wraps in ChartShell
 * for consistent editorial chrome. Falls through to DataTable if no chart_type
 * matches.
 */
import { AreaChart } from './area-chart'
import { BarChart } from './bar-chart'
import { BoxChart } from './box-chart'
import { ChartShell } from './chart-shell'
import { DataTable } from './data-table'
import { HeatmapChart } from './heatmap-chart'
import { HistogramChart } from './histogram-chart'
import { LineChart } from './line-chart'
import { PieChart } from './pie-chart'
import { ScatterChart } from './scatter-chart'
import { rowsToRecords, type ChartConfig, type ChartType, type ResultData } from './types'

interface ChartRendererProps {
  chartType: ChartType | string
  chartConfig: ChartConfig
  result: ResultData
  height?: number
  /** Hide the editorial shell (title + eyebrow). Used inside chat bubbles. */
  bare?: boolean
  eyebrow?: string
  caption?: string
}

export function ChartRenderer({
  chartType,
  chartConfig,
  result,
  height,
  bare = false,
  eyebrow,
  caption,
}: ChartRendererProps) {
  const { rows, columns } = result
  const isEmpty = !rows || rows.length === 0

  const records = rowsToRecords(rows ?? [], columns ?? [])
  const cleanedColumns = columns ?? []

  const body = (() => {
    switch (chartType as ChartType) {
      case 'bar':
        return <BarChart config={chartConfig} columns={cleanedColumns} data={records} height={height} />
      case 'line':
        return <LineChart config={chartConfig} columns={cleanedColumns} data={records} height={height} />
      case 'area':
        return <AreaChart config={chartConfig} columns={cleanedColumns} data={records} height={height} />
      case 'pie':
        return <PieChart config={chartConfig} columns={cleanedColumns} data={records} height={height} />
      case 'scatter':
        return <ScatterChart config={chartConfig} columns={cleanedColumns} data={records} height={height} />
      case 'histogram':
        return <HistogramChart config={chartConfig} columns={cleanedColumns} data={records} height={height} />
      case 'heatmap':
        return <HeatmapChart config={chartConfig} columns={cleanedColumns} data={records} height={height} />
      case 'box':
        return <BoxChart config={chartConfig} columns={cleanedColumns} data={records} height={height} />
      case 'table':
        return <DataTable rows={rows ?? []} columns={cleanedColumns} />
      default:
        // Unknown chart type — fall back to table
        return <DataTable rows={rows ?? []} columns={cleanedColumns} />
    }
  })()

  if (bare) {
    if (isEmpty) {
      return (
        <div className="flex h-32 flex-col items-center justify-center gap-1 border border-dashed border-foreground/20">
          <div className="font-serif text-2xl italic text-muted-foreground/40">∅</div>
          <p className="font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">No data</p>
        </div>
      )
    }
    return body
  }

  return (
    <ChartShell
      title={chartConfig.title}
      eyebrow={eyebrow ?? `Figure · ${chartType}`}
      caption={caption}
      isEmpty={isEmpty}
    >
      {body}
    </ChartShell>
  )
}
