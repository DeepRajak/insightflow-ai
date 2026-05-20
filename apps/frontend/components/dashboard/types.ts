/**
 * Widget shapes — match what's stored in Dashboard.layout_json on the backend.
 *
 * The backend hydrates `chart` widgets with `chart_config`, `result_data`, etc.
 * when GETting a dashboard (see dashboards.py:get_dashboard).
 */

export type WidgetSize = 4 | 6 | 8 | 12  // grid columns (12-col grid)

export interface ChartWidget {
  id: string
  type: 'chart'
  query_id: string
  size: WidgetSize
  // Hydrated by backend on GET; not present until saved + reloaded
  input_text?: string
  generated_sql?: string
  chart_config?: Record<string, unknown>
  result_data?: { columns: string[]; rows: unknown[][] }
  ai_insight?: string
}

export interface KpiWidget {
  id: string
  type: 'kpi_card'
  size: WidgetSize
  config: {
    label: string
    value: string | number
    unit?: string
    delta?: number  // optional pct change
  }
}

export interface TextWidget {
  id: string
  type: 'text'
  size: WidgetSize
  config: {
    title?: string
    body: string
  }
}

export interface FilterWidget {
  id: string
  type: 'filter'
  size: WidgetSize
  config: {
    label: string
    field: string
    kind: 'select' | 'date_range'
    options?: string[]
  }
}

export type Widget = ChartWidget | KpiWidget | TextWidget | FilterWidget

export function genId(): string {
  return `w-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`
}
