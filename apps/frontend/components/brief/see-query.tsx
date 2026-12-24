import { cn } from '@/lib/utils'

/** The query behind a figure, closed until someone asks. Shows nothing when there is no query to show. */
export function SeeQuery({ sql, of, className }: {
  sql?: string | null
  /** What it is the query of, for people who cannot see what it stands beside. */
  of?: string
  className?: string
}) {
  if (!sql) return null
  return (
    <details className={cn('min-w-0 text-sm text-ink-mute', className)}>
      <summary className="w-fit cursor-pointer py-2.5 underline decoration-ink/30 underline-offset-4 hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink">
        See the query{of && <span className="sr-only"> behind {of}</span>}
      </summary>
      <pre
        tabIndex={0}
        aria-label={of ? `The query behind ${of}` : 'The query'}
        className="mb-2 mt-1 max-h-80 overflow-auto whitespace-pre-wrap break-words border border-ink bg-ink p-4 font-mono text-xs leading-relaxed text-paper focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
      >
        {sql}
      </pre>
    </details>
  )
}
