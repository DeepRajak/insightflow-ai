'use client'

import {
  Cell,
  Pie,
  PieChart as RPieChart,
  ResponsiveContainer,
  Tooltip,
} from 'recharts'

import {
  EDITORIAL_PALETTE,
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

export function PieChart({ config, columns, rows, data, height = 280 }: Props) {
  const records = data ?? rowsToRecords(rows ?? [], columns)
  const { x, y } = resolveAxes(config, columns)
  const cleaned = records
    .map((r) => ({ name: String(r[x] ?? '—'), value: toNumber(r[y]) ?? 0 }))
    .filter((r) => r.value > 0)
    // Sort descending — the slice that matters belongs at 12 o'clock
    .sort((a, b) => b.value - a.value)

  return (
    <div className="flex flex-col gap-4 sm:flex-row sm:items-center">
      <ResponsiveContainer width="100%" height={height} className="!w-full sm:!w-[55%]">
        <RPieChart>
          <Tooltip contentStyle={tooltipStyle} />
          <Pie
            data={cleaned}
            dataKey="value"
            nameKey="name"
            innerRadius="42%"
            outerRadius="80%"
            paddingAngle={1}
            stroke="none"
          >
            {cleaned.map((_, i) => (
              <Cell key={i} fill={EDITORIAL_PALETTE[i % EDITORIAL_PALETTE.length]} />
            ))}
          </Pie>
        </RPieChart>
      </ResponsiveContainer>

      {/* Editorial legend — table-style with values */}
      <ol className="flex-1 space-y-1.5 text-sm">
        {cleaned.slice(0, 8).map((r, i) => {
          const total = cleaned.reduce((sum, x) => sum + x.value, 0)
          const pct = total ? (r.value / total) * 100 : 0
          return (
            <li key={r.name} className="flex items-baseline gap-3 border-b border-foreground/10 pb-1">
              <span
                className="inline-block h-2 w-2 shrink-0 translate-y-[-1px] rounded-full"
                style={{ background: EDITORIAL_PALETTE[i % EDITORIAL_PALETTE.length] }}
                aria-hidden
              />
              <span className="flex-1 truncate font-serif text-sm">{r.name}</span>
              <span className="tabular font-mono text-[11px] text-muted-foreground">
                {pct.toFixed(1)}%
              </span>
            </li>
          )
        })}
      </ol>
    </div>
  )
}
