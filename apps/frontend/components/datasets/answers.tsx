'use client'

import { TriangleAlert } from 'lucide-react'

import { useAiContext } from '@/hooks/use-datasets'
import type { DatasetDetail } from '@/lib/api'
import { brokenOf, Definitions } from './definitions'
import { named, plainName, splitsOf } from './facts'
import { Privacy } from './privacy'
import { Rules } from './rules'
import { Part, Section } from './section'

/** Everything that decides what an answer says: the definitions, the team's own rules, and what the AI may not see. */
export function Answers({ data, canEdit, reading }: { data: DatasetDetail; canEdit: boolean; reading: boolean }) {
  const { id } = data
  const broken = brokenOf(data)
  const measures = data.metrics.filter((m) => m.kind === 'measure')
  // One that is broken stays in the list whatever it is, because someone has to mend it.
  const useful = new Set(splitsOf(data).map((m) => m.id))
  const splits = data.metrics.filter((m) => m.kind === 'dimension' && (useful.has(m.id) || broken.has(m.id)))
  const rules = data.context_notes?.trim()

  const definitions = [
    { id: 'definitions', title: 'Figures', list: measures },
    { id: 'splits', title: 'Ways to split a figure', list: splits },
  ].filter((d) => d.list.length)

  return (
    <Section id="answers" title="How answers are made" note="The AI is given all of this with every question">
      <div className="border-t border-ink/20">
        {definitions.map(({ id: part, title, list }) => {
          const n = list.filter((m) => broken.has(m.id)).length
          return (
            <Part
              key={part} id={part} title={title} open={n > 0 || undefined}
              now={n > 0 ? (
                <span className="inline-flex items-center gap-2 text-vermillion-ink">
                  <TriangleAlert className="h-4 w-4 shrink-0" aria-hidden />
                  {n === 1 ? 'One is broken' : `${n} are broken`}, because a column is gone
                </span>
              ) : named(list.map((m) => plainName(m.name)), 4)}
            >
              <Definitions datasetId={id} metrics={list} broken={broken} canEdit={canEdit} />
            </Part>
          )
        })}
        <Part id="rules" title="Your own rules" now={rules ? <span className="line-clamp-1">{rules}</span> : 'None yet'}>
          <Rules id={id} saved={data.context_notes ?? ''} canEdit={canEdit} />
        </Part>
        <Part id="privacy" title="Kept from the AI" now={<Kept id={id} />}>
          <Privacy id={id} columnCount={data.col_count ?? 0} canEdit={canEdit} reading={reading} />
        </Part>
      </div>
    </Section>
  )
}

function Kept({ id }: { id: string }) {
  const { data } = useAiContext(id)
  if (!data) return 'Which columns the AI may read'
  const kept = data.columns.filter((c) => c.hidden).map((c) => plainName(c.name))
  return kept.length ? named(kept, 4) : 'Nothing. It may read every column'
}
