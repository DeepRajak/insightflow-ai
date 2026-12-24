'use client'

import { ArrowUp, Square } from 'lucide-react'
import { useEffect, type KeyboardEvent, type RefObject } from 'react'

import { action } from '@/components/shared/action'

interface Props {
  box: RefObject<HTMLTextAreaElement | null>
  label: string
  value: string
  onChange: (text: string) => void
  onSend: () => void
  /** A question is on its way. The box stays open for the next one; it can be sent once this is answered. */
  busy: boolean
  onStop: () => void
}

const TALLEST = 160

export function ChatInput({ box, label, value, onChange, onSend, busy, onStop }: Props) {
  // As tall as the question, up to a limit.
  useEffect(() => {
    const el = box.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${Math.min(TALLEST, el.scrollHeight)}px`
  }, [box, value])

  function onKeyDown(e: KeyboardEvent) {
    // While typing Japanese or Chinese, Enter picks a word. Safari says so only with the number 229.
    if (e.key !== 'Enter' || e.shiftKey || e.nativeEvent.isComposing || e.keyCode === 229) return
    e.preventDefault()
    onSend()
  }

  return (
    <form onSubmit={(e) => { e.preventDefault(); onSend() }}>
      <label htmlFor="question" className="block truncate text-sm font-medium">{label}</label>
      <div className="mt-1.5 flex items-end gap-2 border border-ink bg-paper-card p-2 focus-within:outline focus-within:outline-2 focus-within:-outline-offset-1 focus-within:outline-ink">
        <textarea
          id="question"
          ref={box}
          rows={1}
          maxLength={2000}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={onKeyDown}
          enterKeyHint="send"
          autoComplete="off"
          className="min-h-10 min-w-0 flex-1 resize-none bg-transparent px-2 py-2 text-base leading-6 outline-none"
        />
        {busy ? (
          <button type="button" onClick={onStop} className={action('secondary', 'shrink-0 px-4 py-2')}>
            <Square className="h-3.5 w-3.5" aria-hidden /> Stop
          </button>
        ) : (
          <button type="submit" disabled={!value.trim()} className={action('primary', 'shrink-0 px-4 py-2')}>
            <ArrowUp className="h-4 w-4" aria-hidden /> Ask
          </button>
        )}
      </div>
    </form>
  )
}
