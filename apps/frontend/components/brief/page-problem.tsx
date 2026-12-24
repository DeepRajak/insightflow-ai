import Link from 'next/link'

import { action } from '@/components/shared/action'
import { LoadError } from '@/components/shared/load-error'
import { ApiError } from '@/lib/api'

/** "Not here" only when the server said so. Anything else is a page that did not load. */
export function PageProblem({
  error,
  what,
  back,
  onRetry,
}: {
  error: unknown
  /** "investigation", "document" */
  what: string
  back: { href: string; label: string }
  onRetry: () => void
}) {
  if (!(error instanceof ApiError && error.status === 404)) {
    return (
      <>
        <h1 className="sr-only">This {what} did not load</h1>
        <LoadError what={`this ${what}`} onRetry={onRetry} />
      </>
    )
  }
  return (
    <div role="alert" className="max-w-lg">
      <h1 className="heading-display text-4xl">This {what} is not here</h1>
      <p className="mt-3 text-ink-mute">It may have been deleted, or it belongs to another workspace.</p>
      <Link href={back.href} className={action('secondary', 'mt-6')}>{back.label}</Link>
    </div>
  )
}
