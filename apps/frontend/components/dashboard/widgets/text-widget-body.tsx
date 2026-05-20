'use client'

import type { TextWidget } from '../types'

interface Props {
  widget: TextWidget
  editable: boolean
  onUpdate: (config: Partial<TextWidget['config']>) => void
}

export function TextWidgetBody({ widget, editable, onUpdate }: Props) {
  if (editable) {
    return (
      <div className="space-y-2">
        <input
          value={widget.config.title ?? ''}
          onChange={(e) => onUpdate({ title: e.target.value })}
          placeholder="Title (optional)"
          className="block w-full border-0 border-b border-foreground/30 bg-transparent px-0 py-1 font-serif text-xl italic focus:border-vermillion focus:outline-none focus:ring-0"
        />
        <textarea
          value={widget.config.body}
          onChange={(e) => onUpdate({ body: e.target.value })}
          placeholder="Write a paragraph for context, narrative, or a note…"
          rows={4}
          className="block w-full border-0 bg-transparent px-0 py-1 font-serif text-base leading-relaxed focus:outline-none focus:ring-0"
        />
      </div>
    )
  }
  return (
    <div>
      {widget.config.title && (
        <h4
          className="mb-2 font-serif text-xl font-light italic"
          style={{ fontVariationSettings: '"opsz" 144' }}
        >
          {widget.config.title}
        </h4>
      )}
      <p className="whitespace-pre-wrap font-serif text-base leading-relaxed">
        {widget.config.body || (
          <span className="italic text-muted-foreground">Empty paragraph.</span>
        )}
      </p>
    </div>
  )
}
