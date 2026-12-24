'use client'

import type { ReactNode } from 'react'

import { Lift } from '@/components/motion'
import { cn } from '@/lib/utils'
import { fitRows, isBlankNote, titleOf, type BoardContent, type FigureWidget, type Widget } from './types'
import { ChartWidgetBody } from './widgets/chart-widget-body'
import { KpiWidgetBody } from './widgets/kpi-widget-body'
import { TextWidgetBody } from './widgets/text-widget-body'
import { WidgetCard } from './widgets/widget-card'

export const GRID = 'grid grid-cols-12 gap-3 sm:gap-4 lg:gap-5'

const SPAN: Record<number, string> = {
  3: 'lg:col-span-3',
  4: 'lg:col-span-4',
  5: 'lg:col-span-5',
  6: 'lg:col-span-6',
  7: 'lg:col-span-7',
  8: 'lg:col-span-8',
  9: 'lg:col-span-9',
  10: 'lg:col-span-10',
  11: 'lg:col-span-11',
  12: 'lg:col-span-12',
}

/**
 * In reading order. On a tablet the small ones go two by two, on a phone only plain numbers do. No row ends in
 * a hole. On a phone an open query needs the whole width.
 */
export function place(widgets: Array<Pick<Widget, 'size' | 'type' | 'config'>>): Array<{ columns: number; className: string }> {
  const columns = fitRows(widgets.map((w) => w.size))
  const tablet = fitRows(columns.map((c) => (c < 6 ? 6 : 12)))
  const phone = fitRows(widgets.map((w) => (w.type === 'kpi_card' && (w.config as FigureWidget['config']).view !== 'trend' ? 6 : 12)))
  return columns.map((c, i) => ({
    columns: c,
    className: cn(
      'min-w-0',
      phone[i] === 6 ? 'col-span-6 max-sm:has-[details[open]]:col-span-12' : 'col-span-12',
      tablet[i] === 6 ? 'sm:col-span-6' : 'sm:col-span-12',
      SPAN[c],
    ),
  }))
}

export function WidgetBody({
  widget,
  content,
  columns,
  pending = false,
  onRetry,
  remove,
  choose,
}: {
  widget: Widget
  content: BoardContent
  /** How wide it is drawn, out of 12. */
  columns: number
  /** Its content is on the way. */
  pending?: boolean
  onRetry?: () => void
  remove?: ReactNode
  choose?: (label: string) => ReactNode
}) {
  if (widget.type === 'chart') {
    return <ChartWidgetBody chart={content.charts.get(widget.query_id)} asOf={content.asOf} pending={pending} onRetry={onRetry} remove={remove} />
  }
  if (widget.type === 'kpi_card') {
    return (
      <KpiWidgetBody
        widget={widget}
        figure={content.figures[widget.id]}
        asOf={content.asOf}
        columns={columns}
        pending={pending}
        onRetry={onRetry}
        choose={choose}
      />
    )
  }
  return <TextWidgetBody widget={widget} />
}

/** A board to read. `lift` picks each sheet up as it scrolls in, and it lies flat once it can be read. */
export function Board({ widgets, content, lift = false }: { widgets: Widget[]; content: BoardContent; lift?: boolean }) {
  const shown = widgets.filter((w) => !isBlankNote(w))
  const spots = place(shown)
  return (
    <div className={GRID}>
      {shown.map((w, i) => {
        const card = (
          <WidgetCard title={titleOf(w, content)} kind={w.type}>
            <WidgetBody widget={w} content={content} columns={spots[i].columns} />
          </WidgetCard>
        )
        return lift ? (
          <Lift key={w.id} angle={18} className={spots[i].className}>{card}</Lift>
        ) : (
          <div key={w.id} className={spots[i].className}>{card}</div>
        )
      })}
    </div>
  )
}

/** The shape of a board, while it loads. */
export function BoardHolder() {
  return (
    <div className={GRID} role="status" aria-label="Loading the dashboard">
      {place(([4, 4, 4, 6, 6] as const).map((size) => ({ size, type: size < 6 ? 'kpi_card' : 'chart', config: {} }))).map(({ columns, className }, i) => (
        <div key={i} className={cn(className, columns < 6 ? 'h-44' : 'h-96', 'animate-pulse bg-ink/10')} />
      ))}
    </div>
  )
}
