import { PageHead as Head } from '@/components/shared/page-head'
import { cn } from '@/lib/utils'

/** The same top as every page, without its rule: the first setting brings one. */
export function PageHead({ title, children }: { title: string; children: React.ReactNode }) {
  return <Head title={title} className="border-0 pb-0">{children}</Head>
}

/** The first list of a setting. The setting's own rule lies above it, so the list starts without one. */
export const ROWS = '[&>:first-child]:pt-0.5'

/** A setting: what it is on the left, the controls on the right. */
export function Block({ title, note, children, className }: {
  title: string; note?: React.ReactNode; children: React.ReactNode; className?: string
}) {
  return (
    <section className={cn('grid gap-x-12 gap-y-5 border-t border-ink pt-6 lg:grid-cols-12', className)}>
      <div className="lg:col-span-4">
        <h2 className="heading-display text-2xl">{title}</h2>
        {note && <div className="mt-2 max-w-sm leading-relaxed text-ink-mute">{note}</div>}
      </div>
      <div className="min-w-0 lg:col-span-8">{children}</div>
    </section>
  )
}

export function AdminsOnly({ what }: { what: string }) {
  return <p className="max-w-xl text-lg text-ink-mute">{what} is for admins of this workspace. Ask one of them, or see who they are under Team.</p>
}
