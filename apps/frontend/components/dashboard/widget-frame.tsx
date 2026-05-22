'use client'

import { CSSProperties, ReactNode } from 'react'
import { useSortable } from '@dnd-kit/sortable'
import { CSS } from '@dnd-kit/utilities'
import { GripVertical, Trash2, Maximize2, Minimize2 } from 'lucide-react'

import { cn } from '@/lib/utils'
import type { WidgetSize } from './types'

interface Props {
  id: string
  eyebrow: string
  title?: string
  size: WidgetSize
  onResize: (size: WidgetSize) => void
  onDelete: () => void
  editable: boolean
  children: ReactNode
}

const SIZE_TO_COL: Record<WidgetSize, string> = {
  4: 'col-span-12 sm:col-span-6 lg:col-span-4',
  6: 'col-span-12 sm:col-span-6',
  8: 'col-span-12 lg:col-span-8',
  12: 'col-span-12',
}

const SIZE_CYCLE: WidgetSize[] = [4, 6, 8, 12]

export function WidgetFrame({
  id, eyebrow, title, size, onResize, onDelete, editable, children,
}: Props) {
  const { attributes, listeners, setNodeRef, transform, transition, isDragging } = useSortable({
    id,
    disabled: !editable,
  })

  const style: CSSProperties = {
    transform: CSS.Transform.toString(transform),
    transition,
    opacity: isDragging ? 0.4 : 1,
  }

  function cycleSize() {
    const i = SIZE_CYCLE.indexOf(size)
    const next = SIZE_CYCLE[(i + 1) % SIZE_CYCLE.length]
    onResize(next)
  }

  function shrinkSize() {
    const i = SIZE_CYCLE.indexOf(size)
    const next = SIZE_CYCLE[(i - 1 + SIZE_CYCLE.length) % SIZE_CYCLE.length]
    onResize(next)
  }

  return (
    <article
      ref={setNodeRef}
      style={style}
      className={cn(
        SIZE_TO_COL[size],
        'group relative border border-foreground/20 bg-paper-card transition-shadow hover:shadow-[3px_3px_0_rgba(10,10,10,0.08)]',
        isDragging && 'ring-2 ring-vermillion',
      )}
    >
      {/* Header band */}
      <header className="flex items-center justify-between border-b border-foreground/15 px-4 py-2">
        <div className="min-w-0">
          <span className="eyebrow block">{eyebrow}</span>
          {title && (
            <h3
              className="truncate font-serif text-base font-light italic leading-tight"
              style={{ fontVariationSettings: '"opsz" 144' }}
            >
              {title}
            </h3>
          )}
        </div>

        {editable && (
          <div className="flex shrink-0 items-center gap-1 opacity-60 transition-opacity group-hover:opacity-100">
            <button
              type="button"
              onClick={shrinkSize}
              aria-label="Shrink widget"
              className="grid h-7 w-7 place-items-center border border-foreground/20 transition-colors hover:bg-foreground hover:text-background"
            >
              <Minimize2 className="h-3 w-3" />
            </button>
            <button
              type="button"
              onClick={cycleSize}
              aria-label="Resize widget"
              className="grid h-7 w-7 place-items-center border border-foreground/20 transition-colors hover:bg-foreground hover:text-background"
            >
              <Maximize2 className="h-3 w-3" />
            </button>
            <button
              type="button"
              onClick={onDelete}
              aria-label="Remove widget"
              className="grid h-7 w-7 place-items-center border border-foreground/20 transition-colors hover:border-destructive hover:bg-destructive hover:text-white"
            >
              <Trash2 className="h-3 w-3" />
            </button>
            <button
              type="button"
              {...attributes}
              {...listeners}
              aria-label="Drag to reorder widget"
              className="grid h-7 w-7 cursor-grab place-items-center border border-foreground/20 transition-colors hover:bg-foreground hover:text-background active:cursor-grabbing"
            >
              <GripVertical className="h-3 w-3" />
            </button>
          </div>
        )}
      </header>

      {/* Body */}
      <div className="p-4">{children}</div>
    </article>
  )
}
