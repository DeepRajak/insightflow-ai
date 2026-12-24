'use client'

import {
  closestCenter, DndContext, KeyboardSensor, PointerSensor, useSensor, useSensors, type Announcements, type DragEndEvent,
} from '@dnd-kit/core'
import { arrayMove, rectSortingStrategy, SortableContext, sortableKeyboardCoordinates, useSortable } from '@dnd-kit/sortable'
import { CSS } from '@dnd-kit/utilities'
import { ChartLine, GripVertical, PenLine, Ruler } from 'lucide-react'
import { useState, type ReactNode } from 'react'

import { usePrefersReducedMotion } from '@/components/motion'
import { action } from '@/components/shared/action'
import { FIELD } from '@/components/shared/field'
import type { BoardDraft } from '@/hooks/use-dashboards'
import { cn } from '@/lib/utils'
import { GRID, place, WidgetBody } from './board'
import { hasContent, isBlankNote, titleOf, type BoardContent, type FigureWidget, type Widget, type WidgetSize } from './types'
import { MenuRow, WidgetMenu } from './widget-menu'
import { NoteEditor } from './widgets/text-widget-body'
import { WidgetCard } from './widgets/widget-card'

const HANDLE =
  'hidden h-10 w-10 cursor-grab touch-none place-items-center text-ink-mute transition-colors hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink active:cursor-grabbing md:grid'

export function BoardEditor({
  draft,
  content,
  pending,
  editing,
  onEdit,
  onChoose,
  onRetry,
  onRemove,
}: {
  draft: BoardDraft
  content: BoardContent
  /** New widgets are being saved or loaded. */
  pending: boolean
  /** The note or chart title being written. */
  editing: string | null
  onEdit: (id: string | null) => void
  /** Point a figure at a measure. */
  onChoose: (figure: FigureWidget) => void
  onRetry: () => void
  onRemove: (widget: Widget) => void
}) {
  const { widgets, latest, change } = draft
  const [said, setSaid] = useState('')
  /** The widget whose menu has just moved the focus somewhere else. */
  const [menuLed, setMenuLed] = useState<string | null>(null)
  const sensors = useSensors(
    useSensor(PointerSensor, { activationConstraint: { distance: 6 } }),
    useSensor(KeyboardSensor, { coordinateGetter: sortableKeyboardCoordinates }),
  )
  const spots = place(widgets)
  const nameOf = (w: Widget) => titleOf(w, content) ?? 'the note'
  const find = (id: unknown) => latest().widgets.findIndex((w) => w.id === id)
  const rank = (id: unknown) => `${find(id) + 1} of ${latest().widgets.length}`

  function moveTo(from: number, to: number) {
    const list = latest().widgets
    if (from < 0 || to < 0 || to >= list.length || from === to) return
    change({ widgets: arrayMove(list, from, to) })
  }

  function step(widget: Widget, by: -1 | 1) {
    moveTo(find(widget.id), find(widget.id) + by)
    setSaid(`${nameOf(widget)} is now ${rank(widget.id)}.`)
  }

  const update = (widget: Widget, now = false) =>
    change({ widgets: latest().widgets.map((w) => (w.id === widget.id ? widget : w)) }, now)

  /** The field goes, and the focus would go with it, so it is handed to the widget's menu. */
  function done(widget: Widget) {
    onEdit(null)
    setTimeout(() => document.querySelector<HTMLElement>(`[data-menu-of="${widget.id}"]`)?.focus())
  }

  const name = (id: unknown) => {
    const w = latest().widgets[find(id)]
    return w ? nameOf(w) : 'It'
  }
  const announcements: Announcements = {
    onDragStart: ({ active }) => `Picked up ${name(active.id)}, ${rank(active.id)}.`,
    onDragOver: ({ active, over }) => (over ? `${name(active.id)} is over place ${rank(over.id)}.` : undefined),
    // It has moved by the time this is asked for.
    onDragEnd: ({ active }) => `${name(active.id)} is now ${rank(active.id)}.`,
    onDragCancel: ({ active }) => `${name(active.id)} was put back.`,
  }

  return (
    <>
      <p role="status" className="sr-only">{said}</p>
      <DndContext
        sensors={sensors}
        collisionDetection={closestCenter}
        onDragEnd={({ active, over }: DragEndEvent) => over && moveTo(find(active.id), find(over.id))}
        accessibility={{
          announcements,
          screenReaderInstructions: {
            draggable: 'Press space to pick it up, the arrow keys to move it, and space again to put it down. Escape puts it back.',
          },
        }}
      >
        <SortableContext items={widgets.map((w) => w.id)} strategy={rectSortingStrategy}>
          <div className={GRID}>
            {widgets.map((w, i) => {
              const title = nameOf(w)
              const open = editing === w.id
              const edit = () => {
                setMenuLed(w.id)
                onEdit(w.id)
              }
              return (
                <Item key={w.id} id={w.id} className={spots[i].className}>
                  {(handle, lifted) => (
                    <WidgetCard
                      title={open && w.type === 'text' ? null : titleOf(w, content)}
                      kind={w.type}
                      lifted={lifted}
                      tools={
                        <>
                          <button
                            type="button"
                            ref={handle.setActivatorNodeRef}
                            {...handle.attributes}
                            {...handle.listeners}
                            aria-label={`Drag ${title}`}
                            className={HANDLE}
                          >
                            <GripVertical className="h-4 w-4" aria-hidden />
                          </button>
                          <WidgetMenu
                            id={w.id}
                            name={title}
                            size={w.size}
                            first={i === 0}
                            last={i === widgets.length - 1}
                            keepFocus={menuLed === w.id}
                            onOpen={() => setMenuLed(null)}
                            onMove={(by) => step(w, by)}
                            onResize={(size) => update({ ...w, size })}
                            onRemove={() => onRemove(w)}
                          >
                            {w.type === 'text' && <MenuRow onSelect={edit}><PenLine aria-hidden /> Edit the note</MenuRow>}
                            {w.type === 'chart' && <MenuRow onSelect={edit}><PenLine aria-hidden /> Rename</MenuRow>}
                            {w.type === 'kpi_card' && (
                              <FigureRows
                                widget={w}
                                trend={(content.figures[w.id]?.series?.length ?? 0) > 2}
                                onChange={update}
                                onChoose={() => {
                                  setMenuLed(w.id)
                                  onChoose(w)
                                }}
                              />
                            )}
                          </WidgetMenu>
                        </>
                      }
                    >
                      {open && w.type === 'text' ? (
                        <NoteEditor widget={w} onChange={(config) => update({ ...w, config })} onDone={() => done(w)} />
                      ) : isBlankNote(w) ? (
                        <div className="flex flex-wrap items-center gap-x-5 gap-y-3">
                          <p className="text-ink-mute">Nothing is written here yet, so visitors do not see it.</p>
                          <button type="button" onClick={() => onEdit(w.id)} className={action('small')}>Write the note</button>
                        </div>
                      ) : (
                        <>
                          {open && w.type === 'chart' && (
                            <form
                              className="mb-4 flex items-end gap-2"
                              onSubmit={(e) => {
                                e.preventDefault()
                                done(w)
                              }}
                            >
                              <label className="min-w-0 flex-1 text-sm font-medium">
                                Title
                                <input
                                  autoFocus
                                  maxLength={200}
                                  value={w.config?.title ?? ''}
                                  placeholder={titleOf({ ...w, config: undefined }, content) ?? undefined}
                                  onChange={(e) => update({ ...w, config: { title: e.target.value } })}
                                  className={FIELD}
                                />
                              </label>
                              <button type="submit" className={action('small', 'h-11')}>Done</button>
                            </form>
                          )}
                          <WidgetBody
                            widget={w}
                            content={content}
                            columns={spots[i].columns}
                            pending={pending && !hasContent(w, content)}
                            onRetry={onRetry}
                            remove={<button type="button" onClick={() => onRemove(w)} className={action('small')}>Remove it</button>}
                            choose={(label) =>
                              w.type === 'kpi_card' && (
                                <button type="button" onClick={() => onChoose(w)} className={action('small')}>{label}</button>
                              )
                            }
                          />
                        </>
                      )}
                    </WidgetCard>
                  )}
                </Item>
              )
            })}
          </div>
        </SortableContext>
      </DndContext>
    </>
  )
}

type Handle = Pick<ReturnType<typeof useSortable>, 'attributes' | 'listeners' | 'setActivatorNodeRef'>

function Item({ id, className, children }: { id: string; className: string; children: (handle: Handle, lifted: boolean) => ReactNode }) {
  const { attributes, listeners, setNodeRef, setActivatorNodeRef, transform, transition, isDragging } = useSortable({ id })
  const reduced = usePrefersReducedMotion()
  return (
    <div
      ref={setNodeRef}
      // Moved, never scaled: widgets differ in size, and a stretched chart cannot be read.
      style={{ transform: CSS.Translate.toString(transform), transition: reduced ? undefined : transition }}
      className={cn(className, isDragging && 'relative z-10')}
    >
      {children({ attributes, listeners, setActivatorNodeRef }, isDragging)}
    </div>
  )
}

function FigureRows({
  widget,
  trend,
  onChange,
  onChoose,
}: {
  widget: FigureWidget
  trend: boolean
  onChange: (widget: FigureWidget) => void
  onChoose: () => void
}) {
  const showing = widget.config.view === 'trend'
  const view = (next: 'number' | 'trend', size: WidgetSize) =>
    onChange({ ...widget, size, config: { ...widget.config, view: next } })
  return (
    <>
      <MenuRow onSelect={onChoose}><Ruler aria-hidden /> {widget.config.measure ? 'Change the measure' : 'Connect it to a measure'}</MenuRow>
      {(trend || showing) && widget.config.measure && (
        <MenuRow onSelect={() => (showing ? view('number', widget.size > 6 ? 4 : widget.size) : view('trend', widget.size < 6 ? 6 : widget.size))}>
          <ChartLine aria-hidden /> {showing ? 'Show only the number' : 'Show the trend'}
        </MenuRow>
      )}
    </>
  )
}
