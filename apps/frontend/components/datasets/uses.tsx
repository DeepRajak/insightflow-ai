'use client'

import Link from 'next/link'

import { useDatasetUses } from '@/hooks/use-datasets'
import type { DatasetUses } from '@/lib/api'
import { count, named } from './facts'
import { Section } from './section'

const MOST = 5

/** What people have built on this data. Not shown while that is not known, or when it is nothing. */
export function UsedIn({ id }: { id: string }) {
  const uses = useDatasetUses(id)
  if (!uses) return null
  const lists = [
    { title: 'Investigations', all: '/investigations', items: uses.investigations.map((x) => ({ id: x.id, name: x.title, href: `/investigations/${x.id}` })) },
    { title: 'Goals', all: '/goals', items: uses.goals.map((x) => ({ id: x.id, name: x.label, href: '/goals' })) },
    { title: 'Dashboards', all: '/dashboards', items: uses.dashboards.map((x) => ({ id: x.id, name: x.name, href: `/dashboards/${x.id}` })) },
  ].filter((l) => l.items.length)
  return (
    <Section id="uses" title="Used in">
      <div className="grid gap-x-10 gap-y-8 md:grid-cols-3">
        {lists.map(({ title, all, items }) => (
          <div key={title} className="min-w-0">
            <h3 className="font-semibold">{title}</h3>
            <ul className="mt-2 border-t border-ink/20">
              {items.slice(0, MOST).map((x) => (
                <li key={x.id} className="border-b border-ink/20">
                  <Link href={x.href} className="flex min-h-11 items-center py-2 leading-snug underline-offset-4 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink">
                    <span className="min-w-0 break-words">{x.name}</span>
                  </Link>
                </li>
              ))}
            </ul>
            {items.length > MOST && (
              <Link href={all} className="link mt-2 inline-flex min-h-10 items-center text-sm font-medium">And {items.length - MOST} more</Link>
            )}
          </div>
        ))}
      </div>
    </Section>
  )
}

/** What goes, or stops working, when the dataset is deleted, by name. */
export function lossOf(uses: DatasetUses | null): string {
  if (!uses) return 'Its answers, findings, investigations, goals and checked reports go with it.'
  const parts = [
    uses.investigations.length && `${count(uses.investigations.length, 'investigation')} (${named(uses.investigations.map((x) => x.title), 2)})`,
    uses.goals.length && `${count(uses.goals.length, 'goal')} (${named(uses.goals.map((x) => x.label))})`,
  ].filter((p) => typeof p === 'string')
  const boards = uses.dashboards.map((x) => x.name)
  return [
    `Its answers, findings and checked reports go with it${parts.length ? `, and so do ${parts.join(' and ')}` : ''}.`,
    boards.length > 0 && `What ${named(boards)} ${boards.length === 1 ? 'shows' : 'show'} from it goes too.`,
  ].filter(Boolean).join(' ')
}
