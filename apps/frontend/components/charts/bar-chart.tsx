'use client'

import {
  Bar,
  BarChart as RBarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'

import {
  EDITORIAL_PALETTE,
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
  /** Allow callers to pass either pre-mapped records OR raw rows */
  data?: Record<string, unknown>[]
  rows?: unknown[][]
  /** If true, colorize each bar from the palette (categorical look) */
  rainbow?: boolean
}

export function BarChart({ config, columns, rows, data, height = 280, rainbow = false }: Props) {
  const records = data ?? rowsToRecords(rows ?? [], columns)
  const { x, y } = resolveAxes(config, columns)

  // Sanitize y values to numbers — recharts silently drops non-numeric
  const cleaned = records.map((r) => ({ ...r, [y]: toNumber(r[y]) ?? 0 }))

  return (
    <ResponsiveContainer width="100%" height={height}>
      <RBarChart data={cleaned} margin={{ top: 8, right: 12, left: -8, bottom: 4 }}>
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
        <Tooltip contentStyle={tooltipStyle} cursor={{ fill: INK, fillOpacity: 0.04 }} />
        <Bar dataKey={y} radius={[0, 0, 0, 0]}>
          {cleaned.map((_, i) => (
            <Cell key={i} fill={rainbow ? EDITORIAL_PALETTE[i % EDITORIAL_PALETTE.length] : VERMILLION} />
          ))}
        </Bar>
      </RBarChart>
    </ResponsiveContainer>
  )
}
