'use client'

import {
  Area,
  AreaChart as RAreaChart,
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

export function AreaChart({ config, columns, rows, data, height = 280 }: Props) {
  const records = data ?? rowsToRecords(rows ?? [], columns)
  const { x, y } = resolveAxes(config, columns)
  const cleaned = records.map((r) => ({ ...r, [y]: toNumber(r[y]) }))
  const gradientId = `vermillion-gradient-${y.replace(/[^a-z0-9]/gi, '')}`

  return (
    <ResponsiveContainer width="100%" height={height}>
      <RAreaChart data={cleaned} margin={{ top: 8, right: 12, left: -8, bottom: 4 }}>
        <defs>
          <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor={VERMILLION} stopOpacity={0.32} />
            <stop offset="100%" stopColor={VERMILLION} stopOpacity={0.02} />
          </linearGradient>
        </defs>
        <CartesianGrid strokeDasharray="2 4" stroke={INK} strokeOpacity={0.08} vertical={false} />
        <XAxis
          dataKey={x}
          tick={{ fontSize: 10, fontFamily: 'var(--font-plex-mono), monospace', fill: INK_MUTE }}
          tickLine={false}
          axisLine={{ stroke: INK, strokeOpacity: 0.3 }}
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
        <Area
          type="monotone"
          dataKey={y}
          stroke={VERMILLION}
          strokeWidth={1.5}
          fill={`url(#${gradientId})`}
        />
      </RAreaChart>
    </ResponsiveContainer>
  )
}
