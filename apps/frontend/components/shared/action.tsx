import { cn } from '@/lib/utils'

const BASE =
  'inline-flex min-h-10 items-center justify-center gap-2 text-sm font-medium transition-[transform,box-shadow,background-color,color] duration-150 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink disabled:pointer-events-none disabled:opacity-50 aria-disabled:pointer-events-none aria-disabled:opacity-50'

const VARIANTS = {
  /** The one main thing to do on a screen. Red stays reserved for what changed in the data. */
  primary: 'border border-ink bg-ink px-5 py-2.5 text-paper-card hover:bg-ink/85 active:translate-y-px',
  secondary: 'border border-ink bg-paper-card px-5 py-2.5 text-ink hover:bg-ink hover:text-paper-card',
  small: 'border border-ink/40 bg-paper-card px-3 py-1.5 text-ink hover:border-ink hover:bg-ink hover:text-paper-card',
  quiet:
    'py-1.5 text-ink-mute underline decoration-ink/30 underline-offset-4 hover:text-ink hover:decoration-ink',
} as const

/** Class names for buttons and links that act, so both look the same. */
export function action(variant: keyof typeof VARIANTS = 'primary', className?: string) {
  return cn(BASE, VARIANTS[variant], className)
}
