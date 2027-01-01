'use client'

import { BadgeCheck, Check, CircleHelp, Info, TriangleAlert } from 'lucide-react'
import { useId, useState } from 'react'
import { toast } from 'sonner'

import { RunItYourself } from '@/components/investigation/run-it-yourself'
import { action } from '@/components/shared/action'
import { problemText } from '@/hooks/use-datasets'
import { useVerifyQuery } from '@/hooks/use-queries'
import { useWorkspace } from '@/hooks/use-workspace'
import type { AIQueryResponse, CheckStatus, Receipt as Evidence } from '@/lib/api'
import { cn, relativeTime } from '@/lib/utils'

const MARK: Record<CheckStatus, typeof Check> = { pass: Check, warn: TriangleAlert, note: Info, unknown: CircleHelp }

/** The outcome of the checks in one sentence, for someone who will read nothing else. */
function verdict(evidence: Evidence, person: boolean, reused: boolean): { text: string; Icon: typeof Check; careful?: boolean } {
  if (evidence.grade === 'unanswered') return { text: 'No figure is given, because this data cannot answer it.', Icon: CircleHelp }
  if (person) return { text: 'Someone on your team checked this answer.', Icon: BadgeCheck }
  const worry = evidence.checks.find((c) => c.status === 'warn')
  if (worry) return { text: `Read this one with care. ${worry.detail}`, Icon: TriangleAlert, careful: true }
  if (reused) return { text: 'This uses a query someone on your team has checked.', Icon: BadgeCheck }
  const n = evidence.claims.length
  if (!n) return { text: 'The query ran. The answer quotes no figures of its own.', Icon: Check }
  if (n === 1) return { text: 'The figure in this answer was found in the result.', Icon: Check }
  return { text: `${n === 2 ? 'Both' : `All ${n}`} figures in this answer were found in the result.`, Icon: Check }
}

/** How the answer was checked. The outcome is worked out from the checks, not claimed by the model. */
export function Receipt({ answer, datasetId, verified }: { answer: AIQueryResponse; datasetId: string; verified: boolean }) {
  const { canEdit } = useWorkspace()
  const verify = useVerifyQuery()
  const id = useId()
  const [open, setOpen] = useState<'checks' | 'query' | null>(null)
  const { evidence, sql } = answer
  if (!evidence) return null

  // The server also grades "verified" when it reused an earlier query that someone had checked.
  const reused = evidence.grade === 'verified' && !answer.is_verified
  const { text, Icon, careful } = verdict(evidence, verified, reused)
  const rows = evidence.rows_in_dataset
  const loaded = evidence.data_loaded_at
  // Assumptions are written out above, so they are not listed twice.
  const checks = evidence.checks.filter((c) => c.label !== 'Assumptions')
  const toggle = (part: 'checks' | 'query') => ({
    type: 'button' as const,
    'aria-expanded': open === part,
    'aria-controls': `${id}${part}`,
    onClick: () => setOpen(open === part ? null : part),
    className: action('quiet', 'min-h-10'),
  })

  return (
    <div className="border-t border-ink/20 pt-4 text-sm">
      <p className="flex gap-2.5 leading-relaxed">
        <Icon className={cn('mt-1 h-4 w-4 shrink-0', careful && 'text-vermillion')} aria-hidden />
        <span>
          {text}
          {rows != null && loaded && (
            <span className="text-ink-mute"> Based on {rows.toLocaleString('en-US')} rows, loaded {relativeTime(loaded)}.</span>
          )}
        </span>
      </p>
      {evidence.assumptions.length > 0 && (
        <p className="mt-2 pl-[1.625rem] leading-relaxed text-ink-mute">
          <span className="font-medium text-ink">It assumed: </span>{evidence.assumptions.join(' ')}
        </p>
      )}
      <div className="mt-1 flex flex-wrap items-center gap-x-6 pl-[1.625rem]">
        {checks.length > 0 && <button {...toggle('checks')}>How it was checked</button>}
        {sql && <button {...toggle('query')}>The query</button>}
      </div>

      <div id={`${id}checks`} hidden={open !== 'checks'} className="pl-[1.625rem] pt-3">
        <ul className="grid gap-x-8 gap-y-3 sm:grid-cols-2">
          {checks.map((c, i) => {
            const Mark = MARK[c.status] ?? CircleHelp
            return (
              <li key={i} className="flex gap-2.5">
                <Mark className={cn('mt-0.5 h-4 w-4 shrink-0', c.status === 'warn' && 'text-vermillion')} aria-hidden />
                <span className="min-w-0 break-words">
                  <span className="font-medium">{c.label}</span>
                  <span className="block leading-relaxed text-ink-mute">{c.detail}</span>
                </span>
              </li>
            )
          })}
        </ul>
        {canEdit && !reused && (
          <button
            type="button"
            disabled={verify.isPending}
            onClick={() =>
              verify.mutate({ queryId: answer.query_id, verified: !verified }, {
                onSuccess: (r) => toast.success(r.is_verified ? 'Marked as checked. Similar questions will learn from it.' : 'No longer marked as checked'),
                onError: (e) => toast.error(problemText(e, 'Could not save that. Try again.')),
              })
            }
            className={action('small', 'mt-4 min-h-10')}
          >
            {verified ? 'Take back "I checked this"' : 'I checked this, it is right'}
          </button>
        )}
      </div>

      <div id={`${id}query`} hidden={open !== 'query'} className="pl-[1.625rem] pt-3">
        <pre tabIndex={0} aria-label="The query" className="max-h-80 overflow-auto border border-ink/20 bg-paper-soft p-3 font-mono text-xs leading-relaxed focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink">
          {sql}
        </pre>
        <div className="mt-3"><RunItYourself datasetId={datasetId} sql={sql} /></div>
      </div>
    </div>
  )
}
