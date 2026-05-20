'use client'

/**
 * Box plot — pure SVG, no Plotly dependency.
 *
 * Computes quartiles client-side per group. Falls back to single-box when
 * only a numeric column is provided (no grouping).
 */
import { useMemo } from 'react'

import {
  INK,
  INK_MUTE,
  VERMILLION,
  resolveAxes,
  rowsToRecords,
  toNumber,
  type ChartProps,
} from './types'

interface Props extends Omit<ChartProps, 'data'> {
  data?: Record<string, unknown>[]
  rows?: unknown[][]
}

interface BoxStat {
  group: string
  min: number
  q1: number
  median: number
  q3: number
  max: number
  outliers: number[]
}

function quantile(sorted: number[], p: number): number {
  if (sorted.length === 0) return 0
  const i = (sorted.length - 1) * p
  const lo = Math.floor(i)
  const hi = Math.ceil(i)
  if (lo === hi) return sorted[lo]
  return sorted[lo] + (sorted[hi] - sorted[lo]) * (i - lo)
}

function computeBox(values: number[]): Omit<BoxStat, 'group'> {
  const sorted = [...values].sort((a, b) => a - b)
  const q1 = quantile(sorted, 0.25)
  const median = quantile(sorted, 0.5)
  const q3 = quantile(sorted, 0.75)
  const iqr = q3 - q1
  const lo = q1 - 1.5 * iqr
  const hi = q3 + 1.5 * iqr
  const inside = sorted.filter((v) => v >= lo && v <= hi)
  const outliers = sorted.filter((v) => v < lo || v > hi)
  return {
    min: inside[0] ?? sorted[0] ?? 0,
    q1,
    median,
    q3,
    max: inside[inside.length - 1] ?? sorted[sorted.length - 1] ?? 0,
    outliers,
  }
}

export function BoxChart({ config, columns, rows, data, height = 280 }: Props) {
  const records = data ?? rowsToRecords(rows ?? [], columns)
  const { x, y } = resolveAxes(config, columns)

  const groups = useMemo<BoxStat[]>(() => {
    // If x col matches y col, treat as a single-box dataset.
    if (x === y || !columns.includes(x)) {
      const vals = records.map((r) => toNumber(r[y])).filter((v): v is number => v !== null)
      return vals.length ? [{ group: y, ...computeBox(vals) }] : []
    }
    const byGroup = new Map<string, number[]>()
    for (const r of records) {
      const g = String(r[x] ?? '—')
      const v = toNumber(r[y])
      if (v === null) continue
      if (!byGroup.has(g)) byGroup.set(g, [])
      byGroup.get(g)!.push(v)
    }
    return Array.from(byGroup.entries()).map(([group, vals]) => ({
      group,
      ...computeBox(vals),
    }))
  }, [records, x, y, columns])

  if (groups.length === 0) {
    return <div className="font-mono text-xs text-muted-foreground">No numeric data to plot.</div>
  }

  const allValues = groups.flatMap((g) => [g.min, g.max, ...g.outliers])
  const yMin = Math.min(...allValues)
  const yMax = Math.max(...allValues)
  const yRange = yMax - yMin || 1
  const W = 600
  const H = height
  const padX = 60
  const padY = 30
  const boxW = (W - padX * 2) / Math.max(1, groups.length)

  const yScale = (v: number) => H - padY - ((v - yMin) / yRange) * (H - padY * 2)

  return (
    <div className="w-full overflow-x-auto">
      <svg viewBox={`0 0 ${W} ${H}`} className="min-w-[420px] w-full" style={{ height }}>
        {/* Y axis */}
        <line x1={padX} y1={padY} x2={padX} y2={H - padY} stroke={INK} strokeOpacity={0.3} />
        {[0, 0.25, 0.5, 0.75, 1].map((p) => {
          const v = yMin + yRange * p
          const y = yScale(v)
          return (
            <g key={p}>
              <line
                x1={padX}
                x2={W - padX}
                y1={y}
                y2={y}
                stroke={INK}
                strokeOpacity={0.06}
                strokeDasharray="2 4"
              />
              <text
                x={padX - 6}
                y={y + 3}
                fontFamily="var(--font-plex-mono), monospace"
                fontSize={10}
                textAnchor="end"
                fill={INK_MUTE}
              >
                {v.toFixed(1)}
              </text>
            </g>
          )
        })}

        {groups.map((g, i) => {
          const cx = padX + boxW * (i + 0.5)
          const w = Math.min(60, boxW * 0.55)
          return (
            <g key={g.group}>
              {/* Whiskers */}
              <line x1={cx} x2={cx} y1={yScale(g.max)} y2={yScale(g.min)} stroke={INK} strokeWidth={0.6} />
              <line x1={cx - w / 4} x2={cx + w / 4} y1={yScale(g.max)} y2={yScale(g.max)} stroke={INK} strokeWidth={0.6} />
              <line x1={cx - w / 4} x2={cx + w / 4} y1={yScale(g.min)} y2={yScale(g.min)} stroke={INK} strokeWidth={0.6} />
              {/* Box */}
              <rect
                x={cx - w / 2}
                y={yScale(g.q3)}
                width={w}
                height={Math.max(2, yScale(g.q1) - yScale(g.q3))}
                fill={VERMILLION}
                fillOpacity={0.22}
                stroke={VERMILLION}
                strokeWidth={1}
              />
              {/* Median */}
              <line
                x1={cx - w / 2}
                x2={cx + w / 2}
                y1={yScale(g.median)}
                y2={yScale(g.median)}
                stroke={INK}
                strokeWidth={1.4}
              />
              {/* Outliers */}
              {g.outliers.map((o, oi) => (
                <circle key={oi} cx={cx} cy={yScale(o)} r={1.5} fill={INK} fillOpacity={0.5} />
              ))}
              {/* Label */}
              <text
                x={cx}
                y={H - padY + 14}
                textAnchor="middle"
                fontFamily="var(--font-plex-mono), monospace"
                fontSize={10}
                fill={INK_MUTE}
              >
                {g.group.length > 12 ? g.group.slice(0, 10) + '…' : g.group}
              </text>
            </g>
          )
        })}
      </svg>
    </div>
  )
}
