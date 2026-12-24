import { ArrowLeft } from 'lucide-react'
import Link from 'next/link'

import { cn } from '@/lib/utils'

/** The top of a page inside the product: the way back, the title, one sentence, and what can be done here. */
export function PageHead({
  title,
  back,
  actions,
  className,
  children,
}: {
  title: React.ReactNode
  /** The page one level up. Leave it out on the pages of the main menu. */
  back?: { href: string; label: string }
  /** Buttons, at the right on a wide screen. */
  actions?: React.ReactNode
  className?: string
  /** What the page is for, in one sentence. */
  children?: React.ReactNode
}) {
  return (
    <header className={cn('border-b border-ink pb-8', className)}>
      {back && (
        <Link
          href={back.href}
          className="mb-2 inline-flex min-h-10 items-center gap-1.5 text-sm text-ink-mute hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
        >
          <ArrowLeft className="h-3.5 w-3.5" aria-hidden /> {back.label}
        </Link>
      )}
      <div className="flex flex-wrap items-end justify-between gap-x-10 gap-y-5">
        <div className="min-w-0 max-w-3xl">
          <h1 className="heading-display break-words text-5xl sm:text-6xl">{title}</h1>
          {children && <p className="mt-4 max-w-2xl text-lg leading-relaxed text-ink-mute">{children}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-3">{actions}</div>}
      </div>
    </header>
  )
}
