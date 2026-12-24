/**
 * Widgets as they are stored in a dashboard's layout_json. What a widget shows (a chart's rows, a
 * measure's value) comes from the server beside the layout and is never saved with it.
 */
import type { DashboardFigure, DashboardWidget } from '@/lib/api'

/** Columns out of 12. */
export const SIZES = [3, 4, 6, 8, 12] as const
export type WidgetSize = (typeof SIZES)[number]

export interface ChartWidget {
  id: string
  type: 'chart'
  size: WidgetSize
  query_id: string
  /** The owner's own title for it. */
  config?: { title?: string }
}

export interface FigureWidget {
  id: string
  type: 'kpi_card'
  size: WidgetSize
  config: {
    label?: string
    /** The measure it follows. */
    dataset_id?: string
    measure?: string
    view?: 'number' | 'trend'
    /** A number somebody typed, from before figures could follow a measure. */
    value?: string | number
    unit?: string
    delta?: number
  }
}

export interface NoteWidget {
  id: string
  type: 'text'
  size: WidgetSize
  config: { title?: string; body?: string }
}

export type Widget = ChartWidget | FigureWidget | NoteWidget

export function genId(): string {
  return `w-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`
}

const words = (v: unknown) => (typeof v === 'string' ? v : undefined)

/** Read a stored layout. Kinds that no longer exist, such as the old filter and date widgets, are left out. */
export function readWidgets(layout: unknown): Widget[] {
  if (!Array.isArray(layout)) return []
  const seen = new Set<string>()
  return layout.flatMap((raw, i): Widget[] => {
    if (!raw || typeof raw !== 'object') return []
    const w = raw as Record<string, unknown>
    const config = (w.config && typeof w.config === 'object' ? w.config : {}) as Record<string, unknown>
    let id = words(w.id) || `old-${i}`
    if (seen.has(id)) id = `${id}-${i}`
    seen.add(id)
    const size = SIZES.find((s) => s === w.size)
    if (w.type === 'chart' && typeof w.query_id === 'string') {
      const title = words(config.title)
      return [{ id, type: 'chart', size: size ?? 6, query_id: w.query_id, ...(title ? { config: { title } } : {}) }]
    }
    if (w.type === 'kpi_card') return [{ id, type: 'kpi_card', size: size ?? 4, config: config as FigureWidget['config'] }]
    if (w.type === 'text') {
      return [{ id, type: 'text', size: size ?? 6, config: { title: words(config.title), body: words(config.body) ?? words(w.text) } }]
    }
    return []
  })
}

/** What the server sent to put in the widgets. */
export interface BoardContent {
  charts: Map<string, DashboardWidget>
  figures: Record<string, DashboardFigure | null>
  /** The date at the top of the page. A widget gives its own only when that is another one. */
  asOf: string | null
}

export function contentOf(board: {
  widgets: DashboardWidget[]
  figures?: Record<string, DashboardFigure | null>
  as_of?: string | null
}): BoardContent {
  const charts = new Map<string, DashboardWidget>()
  for (const w of board.widgets ?? []) if (w.type === 'chart' && w.query_id) charts.set(w.query_id, w)
  return { charts, figures: board.figures ?? {}, asOf: board.as_of ?? null }
}

/** False for a widget that was just added: its content arrives with the next load. */
export function hasContent(widget: Widget, content: BoardContent): boolean {
  if (widget.type === 'chart') return content.charts.has(widget.query_id)
  if (widget.type === 'kpi_card' && widget.config.measure) return widget.id in content.figures
  return true
}

/** Null for a note without a title, which needs no heading. */
export function titleOf(widget: Widget, content: BoardContent): string | null {
  if (widget.type === 'chart') {
    const chart = content.charts.get(widget.query_id)
    if (!chart) return widget.config?.title || 'Chart'
    if (chart.missing) return widget.config?.title || 'A deleted chart'
    // For an answer made in the SQL editor the question is the SQL itself.
    const question = chart.input_text === chart.generated_sql ? null : chart.input_text
    return widget.config?.title || words(chart.chart_config?.title) || question || 'A query'
  }
  if (widget.type === 'kpi_card') return content.figures[widget.id]?.label || widget.config.label || 'Figure'
  return widget.config.title || null
}

/** Nothing written in it yet. That is the owner's business, not a visitor's. */
export const isBlankNote = (w: Widget) => w.type === 'text' && !w.config.title?.trim() && !w.config.body?.trim()

/**
 * How wide each widget is drawn, out of 12. A row that is not full is stretched to fit, so a board
 * never ends in a hole: equal widths are shared out, otherwise the widest one takes what is left.
 */
export function fitRows(sizes: number[]): number[] {
  const out: number[] = []
  let row: number[] = []
  const close = () => {
    const left = 12 - row.reduce((a, b) => a + b, 0)
    if (left > 0 && row.length) {
      if (row.every((s) => s === row[0])) row = row.map(() => 12 / row.length)
      else row[row.indexOf(Math.max(...row))] += left
    }
    out.push(...row)
    row = []
  }
  for (const size of sizes) {
    if (row.reduce((a, b) => a + b, 0) + size > 12) close()
    row.push(size)
  }
  close()
  return out
}
