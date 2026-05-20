'use client'

import {
  CartesianGrid,
  Line,
  LineChart as RLineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import {
  INK,
  INK_MUTE,
  VERMILLION,
  resolveAxes,
  rowsToRecords,
  toNumber,
  type ChartProps,
} from './types'
import { tooltipStyle } from './shared-styles'

interface Props extends Omit<ChartProps, 'data'> {
  data?: Record<string, unknown>[]
  rows?: unknown[][]
}

export function LineChart({ config, columns, rows, data, height = 280 }: Props) {
  const records = data ?? rowsToRecords(rows ?? [], columns)
  const { x, y } = resolveAxes(config, columns)
  const cleaned = records.map((r) => ({ ...r, [y]: toNumber(r[y]) }))

  return (
    <ResponsiveContainer width="100%" height={height}>
      <RLineChart data={cleaned} margin={{ top: 8, right: 12, left: -8, bottom: 4 }}>
        <CartesianGrid strokeDasharray="2 4" stroke={INK} strokeOpacity={0.08} vertical={false} />
        <XAxis
          dataKey={x}
          tick={{ fontSize: 10, fontFamily: 'var(--font-plex-mono), monospace', fill: INK_MUTE }}
          tickLine={false}
          axisLine={{ stroke: INK, strokeOpacity: 0.3 }}
          interval="preserveStartEnd"
        />
        <YAxis
          tick={{ fontSize: 10, fontFamily: 'var(--font-plex-mono), monospace', fill: INK_MUTE }}
          tickLine={false}
          axisLine={false}
          width={48}
        />
        <Tooltip
          contentStyle={tooltipStyle}
          cursor={{ stroke: INK, strokeOpacity: 0.2, strokeDasharray: '4 4' }}
        />
        <Line
          type="monotone"
          dataKey={y}
          stroke={VERMILLION}
          strokeWidth={1.5}
          dot={{ r: 3, fill: VERMILLION, stroke: 'white', strokeWidth: 1 }}
          activeDot={{ r: 5, fill: VERMILLION, stroke: 'white', strokeWidth: 2 }}
        />
      </RLineChart>
    </ResponsiveContainer>
  )
}
