'use client'

import { Check, Copy } from 'lucide-react'
import { useRef, useState } from 'react'

import { action } from '@/components/shared/action'

/** A link or key to copy. `label` names it for screen readers. */
export function CopyField({ value, label }: { value: string; label: string }) {
  const field = useRef<HTMLInputElement>(null)
  const [state, setState] = useState<'ready' | 'copied' | 'refused'>('ready')

  async function copy() {
    try {
      await navigator.clipboard.writeText(value)
      setState('copied')
      setTimeout(() => setState('ready'), 1800)
    } catch {
      // The browser may not allow it. The text is then selected, ready to copy by hand.
      field.current?.select()
      setState('refused')
    }
  }

  return (
    <div>
      <div className="flex items-stretch gap-2">
        <input
          ref={field}
          readOnly
          value={value}
          aria-label={label}
          onFocus={(e) => e.currentTarget.select()}
          className="min-w-0 flex-1 border border-ink/50 bg-paper-card px-3 py-2 font-mono text-xs focus:outline focus:outline-2 focus:outline-offset-2 focus:outline-ink"
        />
        <button type="button" onClick={copy} className={action('small', 'shrink-0')}>
          {state === 'copied' ? <Check className="h-3.5 w-3.5" aria-hidden /> : <Copy className="h-3.5 w-3.5" aria-hidden />}
          {state === 'copied' ? 'Copied' : 'Copy'}
        </button>
      </div>
      <p role="status" className="text-sm text-ink-mute">
        {state === 'refused' && <span className="mt-1.5 block">Your browser did not allow copying. The text is selected, so copy it by hand.</span>}
      </p>
    </div>
  )
}
