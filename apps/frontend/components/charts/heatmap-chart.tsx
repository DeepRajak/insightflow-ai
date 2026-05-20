'use client'

/**
 * Heatmap — pure SVG, no Plotly dependency.
 *
 * Expects rows shaped like (x_column, y_column, z_column) or (x, y, value).
 * Falls back to grid-style cell coloring for non-pivot data.
 */
import { useMemo } from 'react'

import {
  INK,
  INK_MUTE,
  PAPER,
  VERMILLION,
  rowsToRecords,
  toNumber,
  type ChartProps,
} from './types'

interface Props extends Omit<ChartProps, 'data'> {
  data?: Record<string, unknown>[]
  rows?: unknown[][]
}

interface Cell {
  x: string
  y: string
  v: number | null
}

function buildGrid(records: Record<string, unknown>[], xCol: string, yCol: string, vCol: string) {
  const xs = Array.from(new Set(records.map((r) => String(r[xCol] ?? ''))))
  const ys = Array.from(new Set(records.map((r) => String(r[yCol] ?? ''))))
  const map = new Map<string, number>()
  for (const r of records) {
    const key = `${r[xCol]}::${r[yCol]}`
    const v = toNumber(r[vCol])
    if (v !== null) map.set(key, (map.get(key) ?? 0) + v)
  }
  const cells: Cell[] = []
  let min = Number.POSITIVE_INFINITY
  let max = Number.NEGATIVE_INFINITY
  for (const x of xs) {
    for (const y of ys) {
      const v = map.get(`${x}::${y}`) ?? null
      if (v !== null) {
        min = Math.min(min, v)
        max = Math.max(max, v)
      }
      cells.push({ x, y, v })
    }
  }
  return { xs, ys, cells, min, max }
}

/** Map a value 0..1 to vermillion intensity over paper background. */
function intensity(v: number): string {
  // Interpolate alpha-only — keeps the paper bg showing through low values.
  const a = Math.max(0.04, Math.min(0.95, v))
  return `rgba(210, 57, 30, ${a})`
}

export function HeatmapChart({ config, columns, rows, data, height = 320 }: Props) {
  const records = data ?? rowsToRecords(rows ?? [], columns)

  // Pick columns: explicit config wins, else first 3
  const xCol = config.x_column && columns.includes(config.x_column) ? config.x_column : columns[0]
  const yCol = config.y_column && columns.includes(config.y_column) ? config.y_column : columns[1]
  const vCol = config.z_column && columns.includes(config.z_column) ? config.z_column : columns[2] || columns[1]

  const { xs, ys, cells, min, max } = useMemo(
    () => buildGrid(records, xCol, yCol, vCol),
    [records, xCol, yCol, vCol],
  )

  if (xs.length === 0 || ys.length === 0) {
    return (
      <div className="font-mono text-xs text-muted-foreground">
        Heatmap needs three columns (x, y, value).
      </div>
    )
  }

  const cellW = 100 / xs.length
  const cellH = Math.max(20, (height - 60) / ys.length)
  const range = max - min || 1

  return (
    <div className="w-full overflow-x-auto">
      <div className="min-w-[420px]">
        <div className="relative" style={{ height: cellH * ys.length + 32 }}>
          {/* Y labels (left) */}
          <div className="absolute left-0 top-0 flex flex-col" style={{ width: 80 }}>
            {ys.map((y) => (
              <div
                key={y}
                className="flex items-center justify-end pr-2 font-mono text-[10px] uppercase tracking-[0.12em] text-muted-foreground"
                style={{ height: cellH }}
              >
                <span className="truncate">{y}</span>
              </div>
            ))}
          </div>

          {/* Cells */}
          <div className="absolute left-[80px] right-0 top-0">
            {ys.map((y, yi) => (
              <div key={y} className="flex" style={{ height: cellH }}>
                {xs.map((x) => {
                  const cell = cells.find((c) => c.x === x && c.y === y)
                  const norm = cell?.v != null ? (cell.v - min) / range : 0
                  return (
                    <div
                      key={x}
                      className="relative flex-1 border border-paper hover:border-foreground/40"
                      style={{ background: cell?.v != null ? intensity(norm) : PAPER }}
                      title={`${x} × ${y} = ${cell?.v ?? '—'}`}
                    >
                      {/* Only show value if cell is large and value is mid-to-high */}
                      {cellH > 32 && norm > 0.3 && (
                        <span
                          className="tabular absolute inset-0 flex items-center justify-center font-mono text-[10px]"
                          style={{ color: norm > 0.55 ? PAPER : INK }}
                        >
                          {Number(cell?.v).toFixed(0)}
                        </span>
                      )}
                    </div>
                  )
                })}
              </div>
            ))}

            {/* X labels (bottom) */}
            <div className="mt-1 flex">
              {xs.map((x) => (
                <div
                  key={x}
                  className="flex-1 truncate pr-1 text-center font-mono text-[10px] uppercase tracking-[0.12em] text-muted-foreground"
                  style={{ width: `${cellW}%` }}
                >
                  {x}
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Legend */}
        <div className="mt-3 flex items-center gap-2 border-t border-foreground/10 pt-2 font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
          <span>{Number(min).toFixed(1)}</span>
          <div
            className="h-1.5 flex-1"
            style={{
              background: `linear-gradient(to right, ${PAPER}, ${VERMILLION})`,
            }}
          />
          <span>{Number(max).toFixed(1)}</span>
        </div>
      </div>
    </div>
  )
}
