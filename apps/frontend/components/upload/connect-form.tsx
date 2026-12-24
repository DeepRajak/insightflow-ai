import { useId, type ReactNode } from 'react'

import { action } from '@/components/shared/action'
import { cn } from '@/lib/utils'

/** The login of some other system: password managers should not fill it in with the one for this site. */
export const NO_FILL = {
  autoComplete: 'off', autoCapitalize: 'none', spellCheck: false,
  'data-1p-ignore': 'true', 'data-bwignore': 'true', 'data-lpignore': 'true', 'data-form-type': 'other',
} as const

/** The same, for a secret. Browsers ignore "off" on passwords, but do not fill in a "new" one. */
export const SECRET = { ...NO_FILL, type: 'password', autoComplete: 'new-password' } as const

interface FieldIds {
  id: string
  'aria-describedby'?: string
  'aria-invalid'?: boolean
}

export function Field({ label, optional, hint, error, children }: {
  label: string
  optional?: boolean
  hint?: ReactNode
  error?: string | null
  children: (ids: FieldIds) => ReactNode
}) {
  const id = useId()
  const note = error ?? hint
  return (
    <div className="min-w-0">
      <label htmlFor={id} className="block text-sm font-medium">
        {label}{optional && <span className="font-normal text-ink-mute"> (optional)</span>}
      </label>
      {children({ id, 'aria-describedby': note ? `${id}-note` : undefined, 'aria-invalid': error ? true : undefined })}
      {note && (
        <p id={`${id}-note`} role={error ? 'alert' : undefined} className={cn('mt-1.5 text-sm', error ? 'text-vermillion-ink' : 'text-ink-mute')}>
          {note}
        </p>
      )}
    </div>
  )
}

/** What the last try said, and the one button that moves on. The button keeps the focus while it works. */
export function Outcome({ passed, problem, busy, label }: {
  passed: string | null; problem: string | null; busy: boolean; label: string
}) {
  return (
    <div className="space-y-4 border-t border-ink/20 pt-4">
      <div role="status">
        {passed && <p className="border-l-2 border-forest pl-3 text-sm font-medium text-forest">{passed}</p>}
      </div>
      {problem && (
        <div role="alert" className="border-l-2 border-ink pl-3 text-sm">
          <p className="font-medium">That did not work</p>
          <p className="mt-0.5 break-words text-ink-mute">{problem}</p>
        </div>
      )}
      <button type="submit" aria-disabled={busy} className={action('primary', 'w-full')}>{label}</button>
    </div>
  )
}
