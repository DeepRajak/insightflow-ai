'use client'

/**
 * Histogram — bins a single numeric column into N buckets and renders as bars.
 *
 * Two input modes:
 *   1. Pre-binned: rows look like [bin_label, count]  → renders directly
 *   2. Raw: rows look like [value, ...]              → bins client-side
 */
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import {
  INK,
  INK_MUTE,
  VERMILLION,
  rowsToRecords,
  toNumber,
  type ChartProps,
} from './types'
import { tooltipStyle } from './shared-styles'

interface Props extends Omit<ChartProps, 'data'> {
  data?: Record<string, unknown>[]
  rows?: unknown[][]
  /** Number of buckets when binning raw values. */
  bins?: number
}

function binValues(values: number[], bins: number): Array<{ bin: string; count: number }> {
  if (values.length === 0) return []
  const min = Math.min(...values)
  const max = Math.max(...values)
  if (min === max) return [{ bin: min.toString(), count: values.length }]
  const step = (max - min) / bins
  const buckets = Array.from({ length: bins }, (_, i) => ({
    lo: min + step * i,
    hi: min + step * (i + 1),
    count: 0,
  }))
  for (const v of values) {
    const idx = Math.min(bins - 1, Math.floor((v - min) / step))
    buckets[idx].count += 1
  }
  return buckets.map((b) => ({
    bin: `${b.lo.toFixed(1)}–${b.hi.toFixed(1)}`,
    count: b.count,
  }))
}

export function HistogramChart({ config, columns, rows, data, height = 280, bins = 20 }: Props) {
  const records = data ?? rowsToRecords(rows ?? [], columns)

  // Detect pre-binned: 2 cols and 2nd column is numeric across the board.
  const second = columns[1]
  const preBinned = columns.length === 2 && records.every((r) => toNumber(r[second]) !== null)

  let chartData: Array<Record<string, unknown>>
  let xKey: string
  let yKey: string

  if (preBinned) {
    chartData = records
    xKey = columns[0]
    yKey = columns[1]
  } else {
    const valueCol = config.x_column && columns.includes(config.x_column) ? config.x_column : columns[0]
    const values = records.map((r) => toNumber(r[valueCol])).filter((v): v is number => v !== null)
    chartData = binValues(values, bins)
    xKey = 'bin'
    yKey = 'count'
  }

  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={chartData} margin={{ top: 8, right: 12, left: -8, bottom: 4 }}>
        <CartesianGrid strokeDasharray="2 4" stroke={INK} strokeOpacity={0.08} vertical={false} />
        <XAxis
          dataKey={xKey}
          tick={{ fontSize: 9, fontFamily: 'var(--font-plex-mono), monospace', fill: INK_MUTE }}
          tickLine={false}
          axisLine={{ stroke: INK, strokeOpacity: 0.3 }}
          interval="preserveStartEnd"
        />
        <YAxis
          tick={{ fontSize: 10, fontFamily: 'var(--font-plex-mono), monospace', fill: INK_MUTE }}
          tickLine={false}
          axisLine={false}
          width={36}
        />
        <Tooltip contentStyle={tooltipStyle} cursor={{ fill: INK, fillOpacity: 0.04 }} />
        <Bar dataKey={yKey} fill={VERMILLION} />
      </BarChart>
    </ResponsiveContainer>
  )
}
