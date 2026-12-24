'use client'

import { action } from '@/components/shared/action'
import { FIELD } from '@/components/shared/field'
import type { NoteWidget } from '../types'

export function TextWidgetBody({ widget }: { widget: NoteWidget }) {
  const body = widget.config.body?.trim()
  return body ? <p className="max-w-prose whitespace-pre-wrap break-words leading-relaxed">{body}</p> : null
}

export function NoteEditor({
  widget,
  onChange,
  onDone,
}: {
  widget: NoteWidget
  onChange: (config: NoteWidget['config']) => void
  onDone: () => void
}) {
  return (
    <div className="space-y-4">
      <label className="block text-sm font-medium">
        Title, if it needs one
        <input
          autoFocus
          maxLength={200}
          value={widget.config.title ?? ''}
          onChange={(e) => onChange({ ...widget.config, title: e.target.value })}
          className={FIELD}
        />
      </label>
      <label className="block text-sm font-medium">
        Note
        <textarea
          rows={5}
          maxLength={8000}
          value={widget.config.body ?? ''}
          onChange={(e) => onChange({ ...widget.config, body: e.target.value })}
          placeholder="What should a reader know about these figures?"
          className={FIELD}
        />
      </label>
      <button type="button" onClick={onDone} className={action('small')}>Done</button>
    </div>
  )
}
