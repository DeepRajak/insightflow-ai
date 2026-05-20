'use client'

import { ChartRenderer } from '@/components/charts'
import type { ChartWidget } from '../types'

export function ChartWidgetBody({ widget }: { widget: ChartWidget }) {
  if (!widget.result_data || widget.result_data.rows.length === 0) {
    return (
      <div className="flex h-48 items-center justify-center font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
        No data — re-run the query to refresh
      </div>
    )
  }
  return (
    <div className="space-y-2">
      {widget.ai_insight && (
        <p className="font-serif text-sm italic leading-relaxed text-muted-foreground">
          {widget.ai_insight}
        </p>
      )}
      <ChartRenderer
        chartType={(widget.chart_config?.chart_type as string) ?? 'table'}
        chartConfig={(widget.chart_config as Record<string, unknown>) ?? {}}
        result={widget.result_data}
        height={widget.size >= 8 ? 320 : 220}
        bare
      />
    </div>
  )
}
