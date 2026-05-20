'use client'

/**
 * DashboardCanvas — the drag-and-drop grid that holds widgets.
 *
 * Uses @dnd-kit/sortable for reorder. Widgets self-size via .col-span classes.
 * On every reorder/resize/edit, calls `onChange` so the parent can persist.
 */
import {
  closestCenter,
  DndContext,
  KeyboardSensor,
  PointerSensor,
  useSensor,
  useSensors,
  type DragEndEvent,
} from '@dnd-kit/core'
import {
  arrayMove,
  rectSortingStrategy,
  SortableContext,
  sortableKeyboardCoordinates,
} from '@dnd-kit/sortable'

import { ChartWidgetBody } from './widgets/chart-widget-body'
import { KpiWidgetBody } from './widgets/kpi-widget-body'
import { TextWidgetBody } from './widgets/text-widget-body'
import { WidgetFrame } from './widget-frame'
import type { Widget, WidgetSize } from './types'

interface Props {
  widgets: Widget[]
  onChange: (next: Widget[]) => void
  editable?: boolean
}

export function DashboardCanvas({ widgets, onChange, editable = true }: Props) {
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  )

  function handleDragEnd(e: DragEndEvent) {
    const { active, over } = e
    if (!over || active.id === over.id) return
    const oldIdx = widgets.findIndex((w) => w.id === active.id)
    const newIdx = widgets.findIndex((w) => w.id === over.id)
    if (oldIdx === -1 || newIdx === -1) return
    onChange(arrayMove(widgets, oldIdx, newIdx))
  }

  function resizeWidget(id: string, size: WidgetSize) {
    onChange(widgets.map((w) => (w.id === id ? { ...w, size } : w)))
  }

  function deleteWidget(id: string) {
    onChange(widgets.filter((w) => w.id !== id))
  }

  function updateConfig<T extends 'kpi_card' | 'text' | 'filter'>(
    id: string,
    type: T,
    patch: Partial<Record<string, unknown>>,
  ) {
    onChange(
      widgets.map((w) => {
        if (w.id !== id || w.type !== type) return w
        return { ...w, config: { ...(w as { config: object }).config, ...patch } } as Widget
      }),
    )
  }

  if (widgets.length === 0) {
    return <EmptyCanvas editable={editable} />
  }

  const content = widgets.map((w) => {
    const eyebrow = labelFor(w)
    const title = titleFor(w)
    return (
      <WidgetFrame
        key={w.id}
        id={w.id}
        eyebrow={eyebrow}
        title={title}
        size={w.size}
        editable={editable}
        onResize={(size) => resizeWidget(w.id, size)}
        onDelete={() => deleteWidget(w.id)}
      >
        {w.type === 'chart' && <ChartWidgetBody widget={w} />}
        {w.type === 'kpi_card' && (
          <KpiWidgetBody
            widget={w}
            editable={editable}
            onUpdate={(patch) => updateConfig(w.id, 'kpi_card', patch)}
          />
        )}
        {w.type === 'text' && (
          <TextWidgetBody
            widget={w}
            editable={editable}
            onUpdate={(patch) => updateConfig(w.id, 'text', patch)}
          />
        )}
        {w.type === 'filter' && (
          <div className="text-sm italic text-muted-foreground">
            Filter widgets are coming in the next release.
          </div>
        )}
      </WidgetFrame>
    )
  })

  return (
    <DndContext sensors={sensors} collisionDetection={closestCenter} onDragEnd={handleDragEnd}>
      <SortableContext items={widgets.map((w) => w.id)} strategy={rectSortingStrategy}>
        <div className="grid grid-cols-12 gap-4">{content}</div>
      </SortableContext>
    </DndContext>
  )
}

function labelFor(w: Widget): string {
  if (w.type === 'chart') return `Figure · ${w.input_text?.slice(0, 28) ?? 'pinned query'}`
  if (w.type === 'kpi_card') return 'Indicator'
  if (w.type === 'text') return 'Note'
  return 'Filter'
}

function titleFor(w: Widget): string | undefined {
  if (w.type === 'chart')
    return (w.chart_config?.title as string) ?? w.input_text ?? undefined
  if (w.type === 'kpi_card') return w.config.label
  if (w.type === 'text') return w.config.title
  return w.config.label
}

function EmptyCanvas({ editable }: { editable: boolean }) {
  return (
    <div className="relative flex h-72 flex-col items-center justify-center gap-3 border-2 border-dashed border-foreground/25 bg-paper-soft text-center">
      <div className="grain pointer-events-none absolute inset-0 opacity-30" />
      <div className="relative">
        <span className="font-serif text-5xl italic text-vermillion/40">¶</span>
        <h3
          className="mt-3 font-serif text-2xl font-light italic"
          style={{ fontVariationSettings: '"opsz" 144' }}
        >
          A blank dashboard awaits.
        </h3>
        {editable ? (
          <p className="mx-auto mt-2 max-w-sm font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
            Add a widget from the toolbox, or pin a query from the chat.
          </p>
        ) : (
          <p className="mx-auto mt-2 max-w-sm font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
            This dashboard has no widgets yet.
          </p>
        )}
      </div>
    </div>
  )
}
