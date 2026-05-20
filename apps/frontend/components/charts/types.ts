/**
 * Shared chart types.
 *
 * The backend AI service emits chart_type + chart_config + result_data
 * (see app/services/ai/prompts.py). Frontend just renders.
 */

export type ChartType =
  | 'bar'
  | 'line'
  | 'area'
  | 'pie'
  | 'scatter'
  | 'histogram'
  | 'heatmap'
  | 'box'
  | 'table'

export interface ChartConfig {
  x_column?: string
  y_column?: string
  z_column?: string         // heatmap value column
  color_column?: string     // optional grouping
  title?: string
  aggregate?: 'sum' | 'avg' | 'count' | 'max' | 'min'
}

export interface ResultData {
  columns: string[]
  rows: unknown[][]
}

export interface ChartProps {
  config: ChartConfig
  data: Record<string, unknown>[]
  columns: string[]
  height?: number
}

/** Editorial chart palette — vermillion-anchored, ink-grounded. */
export const EDITORIAL_PALETTE = [
  '#D2391E', // vermillion
  '#1F4D3A', // forest
  '#0A0A0A', // ink
  '#A82C18', // vermillion-ink
  '#605A4D', // ink-mute
  '#EE6943', // vermillion-soft
] as const

export const VERMILLION = '#D2391E'
export const INK = '#0A0A0A'
export const PAPER = '#FAF7F2'
export const INK_MUTE = '#605A4D'

/** Convert rows + columns into the array-of-records shape recharts wants. */
export function rowsToRecords(
  rows: unknown[][],
  columns: string[],
): Record<string, unknown>[] {
  return rows.map((r) => Object.fromEntries(columns.map((c, i) => [c, r[i]])))
}

/** Resolve x/y column names — fall back to first/second columns. */
export function resolveAxes(
  config: ChartConfig,
  columns: string[],
): { x: string; y: string } {
  return {
    x: config.x_column && columns.includes(config.x_column) ? config.x_column : columns[0],
    y: config.y_column && columns.includes(config.y_column) ? config.y_column : columns[1] || columns[0],
  }
}

/** Coerce a value to a number, returning null for non-numerics. */
export function toNumber(v: unknown): number | null {
  if (typeof v === 'number') return Number.isFinite(v) ? v : null
  if (typeof v === 'string' && v.trim() !== '') {
    const n = Number(v)
    return Number.isFinite(n) ? n : null
  }
  return null
}
