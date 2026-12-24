'use client'

/**
 * A plain textarea over the same text in colour. It keeps what the browser gives a text field (undo,
 * spelling out to screen readers, phone keyboards) and costs 2 KB. The editor it replaced was 900 KB.
 */
import { useRef, type KeyboardEvent, type RefObject } from 'react'

import { cn } from '@/lib/utils'
import { lines, type Piece } from './highlight'

const COLOUR: Record<Piece['kind'], string> = {
  comment: 'text-ink-mute',
  text: 'text-[#1A7F50]',
  name: 'text-ink',
  number: 'text-[#94407F]',
  keyword: 'text-[#2F6DB0]',
  plain: 'text-ink',
}

// Both layers must break lines in the same places, so they share every rule that affects width.
const SHARED = 'whitespace-pre-wrap break-words py-3 pl-12 pr-4 font-mono text-base leading-6 sm:text-sm sm:leading-6'

/** Type into the box as a person would, so that Ctrl+Z takes it back. */
export function insertText(box: HTMLTextAreaElement | null, text: string, all = false) {
  if (!box) return
  box.focus()
  if (all) box.select()
  if (document.execCommand('insertText', false, text)) return
  box.setRangeText(text, box.selectionStart, box.selectionEnd, 'end')
  box.dispatchEvent(new Event('input', { bubbles: true }))
}

/** Two spaces, or with several lines selected, two in front of each. */
function indent(box: HTMLTextAreaElement) {
  const { value: sql, selectionStart, selectionEnd } = box
  if (!sql.slice(selectionStart, selectionEnd).includes('\n')) return insertText(box, '  ')
  const from = sql.slice(0, selectionStart).lastIndexOf('\n') + 1
  const moved = sql.slice(from, selectionEnd).replace(/^(?=.)/gm, '  ')
  box.setSelectionRange(from, selectionEnd)
  insertText(box, moved)
  box.setSelectionRange(from, from + moved.length)
}

interface Props {
  box: RefObject<HTMLTextAreaElement | null>
  value: string
  onChange: (sql: string) => void
  onRun: () => void
  /** The part the database could not read. */
  mark?: { from: number; to: number } | null
  /** Ids of the hint and the error, for screen readers. */
  describedBy: string
  invalid: boolean
}

export function SqlEditor({ box, value, onChange, onRun, mark, describedBy, invalid }: Props) {
  // Tab indents. After Escape it moves on to the next control instead, so nobody is stuck in here.
  const leaving = useRef(false)

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.nativeEvent.isComposing) return
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
      e.preventDefault()
      onRun()
    } else if (e.key === 'Tab' && !e.shiftKey && !e.ctrlKey && !e.altKey && !leaving.current) {
      e.preventDefault()
      indent(e.currentTarget)
    } else if (e.key === 'Enter' && !e.shiftKey) {
      const { value: sql, selectionStart } = e.currentTarget
      const margin = sql.slice(sql.lastIndexOf('\n', selectionStart - 1) + 1, selectionStart).match(/^ */)?.[0]
      if (margin) {
        e.preventDefault()
        insertText(e.currentTarget, `\n${margin}`)
      }
    }
    leaving.current = e.key === 'Escape'
  }

  return (
    <div className="max-h-[26rem] min-h-52 overflow-y-auto focus-within:outline focus-within:outline-2 focus-within:outline-ink">
      <div className="relative min-h-52">
        <div aria-hidden className={SHARED}>
          {lines(value).map((line, i) => (
            <div key={i} className="relative min-h-6">
              <span className="absolute -left-12 w-9 select-none text-right text-ink-mute">{i + 1}</span>
              {line.map((p) => (
                <span
                  key={p.from}
                  className={cn(COLOUR[p.kind], mark && p.from < mark.to && p.from + p.text.length > mark.from && 'bg-ink/10 text-ink underline decoration-ink decoration-wavy underline-offset-4')}
                >
                  {p.text}
                </span>
              ))}
            </div>
          ))}
        </div>
        <textarea
          ref={box}
          aria-label="SQL"
          aria-describedby={describedBy}
          aria-invalid={invalid}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={onKeyDown}
          onBlur={() => { leaving.current = false }}
          maxLength={20000}
          spellCheck={false}
          autoCapitalize="off"
          autoCorrect="off"
          autoComplete="off"
          className={cn(SHARED, 'absolute inset-0 h-full w-full resize-none overflow-hidden border-0 bg-transparent text-transparent caret-ink outline-none selection:bg-ink/15 selection:text-transparent')}
        />
      </div>
    </div>
  )
}
