'use client'

import {
  CartesianGrid,
  ResponsiveContainer,
  Scatter,
  ScatterChart as RScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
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

export function ScatterChart({ config, columns, rows, data, height = 280 }: Props) {
  const records = data ?? rowsToRecords(rows ?? [], columns)
  const { x, y } = resolveAxes(config, columns)
  const cleaned = records.map((r) => ({
    ...r,
    [x]: toNumber(r[x]),
    [y]: toNumber(r[y]),
  })).filter((r) => r[x] != null && r[y] != null)

  return (
    <ResponsiveContainer width="100%" height={height}>
      <RScatterChart margin={{ top: 8, right: 12, left: -8, bottom: 4 }}>
        <CartesianGrid strokeDasharray="2 4" stroke={INK} strokeOpacity={0.08} />
        <XAxis
          type="number"
          dataKey={x}
          name={x}
          tick={{ fontSize: 10, fontFamily: 'var(--font-plex-mono), monospace', fill: INK_MUTE }}
          tickLine={false}
          axisLine={{ stroke: INK, strokeOpacity: 0.3 }}
        />
        <YAxis
          type="number"
          dataKey={y}
          name={y}
          tick={{ fontSize: 10, fontFamily: 'var(--font-plex-mono), monospace', fill: INK_MUTE }}
          tickLine={false}
          axisLine={false}
          width={48}
        />
        <ZAxis range={[40, 40]} />
        <Tooltip
          contentStyle={tooltipStyle}
          cursor={{ strokeDasharray: '4 4', stroke: INK, strokeOpacity: 0.2 }}
        />
        <Scatter data={cleaned} fill={VERMILLION} fillOpacity={0.7} stroke={VERMILLION} />
      </RScatterChart>
    </ResponsiveContainer>
  )
}
