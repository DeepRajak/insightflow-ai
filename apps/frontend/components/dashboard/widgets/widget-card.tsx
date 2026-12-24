import type { ReactNode } from 'react'

import { SeeQuery } from '@/components/brief/see-query'
import { cn } from '@/lib/utils'

/** The sheet a widget is printed on. Notes sit on the page itself, under a rule. */
export function WidgetCard({
  title,
  kind,
  tools,
  lifted = false,
  children,
}: {
  title: string | null
  kind: 'chart' | 'kpi_card' | 'text'
  tools?: ReactNode
  /** Picked up, while it is being moved. */
  lifted?: boolean
  children: ReactNode
}) {
  return (
    <article
      className={cn(
        'flex h-full min-w-0 flex-col',
        kind === 'text' ? 'border-t border-ink bg-background pt-4' : 'border border-ink/25 bg-paper-card p-4 sm:p-5',
        lifted && 'shadow-[8px_8px_0_#0A0A0A]',
      )}
    >
      {(title || tools) && (
        <header className="mb-3 flex items-start justify-between gap-4">
          {title && (
            <h2
              className={cn(
                'min-w-0 break-words',
                kind === 'kpi_card' ? 'text-base font-medium' : 'heading-display text-2xl',
              )}
            >
              {title}
            </h2>
          )}
          {/* Pulled out, so the marks line up with the sheet's edge and the title keeps its own height. */}
          {tools && <div className="-my-2 -mr-2.5 ml-auto flex shrink-0 items-center gap-1">{tools}</div>}
        </header>
      )}
      {children}
    </article>
  )
}

/** The date of the data and, when it may be read, the query. */
export function WidgetFoot({ date, sql, of }: { date?: string | null; sql?: string | null; of?: string }) {
  if (!date && !sql) return null
  return (
    <footer className="mt-auto flex flex-wrap items-baseline justify-between gap-x-6 pt-4 text-sm text-ink-mute">
      {date && <p>{date}</p>}
      <SeeQuery sql={sql} of={of} className="-my-1.5 open:basis-full" />
    </footer>
  )
}

/** A widget that cannot show its content: what happened, and one thing to do about it. */
export function WidgetProblem({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-1 flex-col items-start justify-center gap-3 border-l-2 border-ink/30 py-2 pl-4">
      <p className="text-ink-mute">{children}</p>
      {action}
    </div>
  )
}
