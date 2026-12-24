'use client'

import { Check, Eye, EyeOff, Loader2 } from 'lucide-react'
import { useId, useState, useSyncExternalStore } from 'react'

import { action } from '@/components/shared/action'
import { FIELD } from '@/components/shared/field'
import { cn } from '@/lib/utils'

// Fields keep their own value and forms read it with FormData. A password manager can fill a field
// before React has started, and a value kept in state would then still be empty.

export interface FieldProps extends Omit<React.ComponentProps<'input'>, 'id' | 'name'> {
  label: string
  name: string
  error?: string | null
  hint?: React.ReactNode
}

function useField({ error, hint, 'aria-describedby': also, 'aria-invalid': invalid }: Pick<FieldProps, 'error' | 'hint' | 'aria-describedby' | 'aria-invalid'>) {
  const id = useId()
  const note = error || hint ? `${id}-note` : undefined
  return {
    id,
    invalid: error ? true : invalid,
    describedBy: [note, also].filter(Boolean).join(' ') || undefined,
    note: note && (
      <p id={note} className={cn('mt-1.5 text-sm', error ? 'text-vermillion-ink' : 'text-ink-mute')}>
        {error || hint}
      </p>
    ),
  }
}

export function TextField({ label, error, hint, className, 'aria-describedby': also, 'aria-invalid': invalid, ...input }: FieldProps) {
  const field = useField({ error, hint, 'aria-describedby': also, 'aria-invalid': invalid })
  return (
    <div>
      <label htmlFor={field.id} className="font-medium">{label}</label>
      <input
        {...input}
        id={field.id}
        aria-invalid={field.invalid}
        aria-describedby={field.describedBy}
        className={cn(FIELD, 'h-12 sm:text-base', field.invalid && 'border-destructive', className)}
      />
      {field.note}
    </div>
  )
}

export function PasswordField({ label, error, hint, className, 'aria-describedby': also, 'aria-invalid': invalid, ...input }: FieldProps) {
  const [shown, setShown] = useState(false)
  const field = useField({ error, hint, 'aria-describedby': also, 'aria-invalid': invalid })
  return (
    <div>
      <label htmlFor={field.id} className="font-medium">{label}</label>
      <div className="relative mt-1.5">
        <input
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          {...input}
          id={field.id}
          type={shown ? 'text' : 'password'}
          aria-invalid={field.invalid}
          aria-describedby={field.describedBy}
          className={cn(FIELD, 'mt-0 h-12 pr-12 sm:text-base', field.invalid && 'border-destructive', className)}
        />
        <button
          type="button"
          onClick={() => setShown((v) => !v)}
          aria-label={`${shown ? 'Hide' : 'Show'} ${label.toLowerCase()}`}
          className="absolute right-0 top-0 grid h-12 w-12 place-items-center text-ink-mute hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-4 focus-visible:outline-ink"
        >
          {shown ? <EyeOff className="h-4 w-4" aria-hidden /> : <Eye className="h-4 w-4" aria-hidden />}
        </button>
      </div>
      {field.note}
    </div>
  )
}

const MIN = 8
// The server's hashing reads no further than this. Letters with accents and emoji take more than one byte.
const MAX_BYTES = 72
const longEnough = (value: string) => [...value].length >= MIN
const tooLong = (value: string) => new TextEncoder().encode(value).length > MAX_BYTES
const TOO_LONG = `That is too long. Use ${MAX_BYTES} characters at most, or fewer with accents or emoji.`

/** Why a new password cannot be used, or null when it can. */
export function passwordProblem(value: string): string | null {
  if (!value) return 'Choose a password.'
  if (!longEnough(value)) return `Use at least ${MIN} characters.`
  return tooLong(value) ? TOO_LONG : null
}

/** For choosing a password: the rule is on show from the start and ticks itself off. */
export function NewPasswordField({ onChange, error, ...props }: FieldProps) {
  const [value, setValue] = useState('')
  const ok = longEnough(value)
  return (
    <PasswordField
      autoComplete="new-password"
      required
      {...props}
      error={tooLong(value) ? TOO_LONG : ok ? null : error}
      hint={
        <span className={cn('inline-flex items-center gap-1.5', ok && 'text-forest')}>
          {ok && <Check className="h-3.5 w-3.5" aria-hidden />}
          At least {MIN} characters
        </span>
      }
      onChange={(e) => {
        setValue(e.target.value)
        onChange?.(e)
      }}
    />
  )
}

export function emailProblem(value: string): string | null {
  if (!value) return 'Enter your email address.'
  return /^\S+@\S+\.\S+$/.test(value) ? null : 'That does not look like an email address. Check it for a typo.'
}

/** What a form holds right now, including anything a password manager filled in. */
export function readForm(form: HTMLFormElement): Record<string, string> {
  return Object.fromEntries([...new FormData(form)].map(([k, v]) => [k, typeof v === 'string' ? v : '']))
}

/** Move to the first field that needs another look. */
export function focusField(form: HTMLFormElement, name: string) {
  const field = form.elements.namedItem(name)
  if (field instanceof HTMLInputElement) {
    field.focus()
    field.select()
  }
}

/** The one place a form says what went wrong. Give it an `id` when a field should point to it. */
export function FormError({ id, className, children }: { id?: string; className?: string; children?: React.ReactNode }) {
  return (
    <div id={id} role="alert">
      {children && <p className={cn('border-l-2 border-destructive pl-4 leading-relaxed', className)}>{children}</p>}
    </div>
  )
}

const noop = () => () => {}

export function SubmitButton({
  pending,
  busy,
  className,
  children,
}: {
  pending: boolean
  /** What the button says while it works. */
  busy: string
  className?: string
  children: React.ReactNode
}) {
  // Before React has started, the browser would submit the form itself and put the fields in the address.
  const started = useSyncExternalStore(noop, () => true, () => false)
  return (
    <button
      type="submit"
      disabled={pending || !started}
      className={action('primary', cn(!pending && 'disabled:opacity-100', className))}
    >
      {pending && <Loader2 className="h-4 w-4 animate-spin" aria-hidden />}
      {pending ? busy : children}
    </button>
  )
}
