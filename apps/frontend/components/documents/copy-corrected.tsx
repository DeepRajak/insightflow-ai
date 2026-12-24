'use client'

import { Check, Copy } from 'lucide-react'
import { useState } from 'react'

import { action } from '@/components/shared/action'
import type { CheckedFigure } from '@/lib/api'
import { correctedText } from './corrected'

const count = (n: number) => (n === 1 ? 'one figure' : `${n} figures`)

/** The same text with the wrong figures put right, ready to paste back. */
export function CopyCorrected({ text, figures }: { text: string; figures: CheckedFigure[] }) {
  const [state, setState] = useState<'ready' | 'copied' | 'refused'>('ready')
  const fixed = correctedText(text, figures)
  if (!fixed.changed && !fixed.left.length) return null

  async function copy() {
    try {
      await navigator.clipboard.writeText(fixed.text)
      setState('copied')
    } catch {
      setState('refused')
    }
  }
  return (
    <div className="mt-8">
      {fixed.changed > 0 && (
        <button type="button" onClick={copy} className={action('primary')}>
          {state === 'copied' ? <Check className="h-4 w-4" aria-hidden /> : <Copy className="h-4 w-4" aria-hidden />}
          Copy the corrected text
        </button>
      )}
      <div role="status" className="text-sm leading-relaxed text-ink-mute">
        {state === 'copied' && <p className="mt-3">Copied, with {count(fixed.changed)} changed to what the data says.</p>}
        {state === 'refused' && <p className="mt-3">Your browser did not allow copying. Copy it from here instead.</p>}
      </div>
      {state === 'refused' && (
        <textarea
          readOnly
          value={fixed.text}
          rows={6}
          aria-label="The corrected text"
          onFocus={(e) => e.currentTarget.select()}
          className="mt-3 w-full border border-ink/50 bg-paper-card p-3 text-base leading-relaxed"
        />
      )}
      {fixed.left.length > 0 && (
        <div className="mt-4 max-w-prose text-sm leading-relaxed">
          <p>{fixed.changed ? 'Not changed, because' : 'These need new words, because'} another number alone may not make the sentence true:</p>
          <ul className="mt-2 space-y-1 border-l-2 border-vermillion pl-4 text-ink-mute">
            {fixed.left.map((f) => <li key={f.id} className="break-words">{f.sentence}</li>)}
          </ul>
        </div>
      )}
    </div>
  )
}
