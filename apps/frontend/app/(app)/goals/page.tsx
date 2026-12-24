'use client'

import dynamic from 'next/dynamic'
import Link from 'next/link'
import { useEffect, useState } from 'react'

import { ENOUGH_TO_FILTER, ListTools, NoMatch } from '@/components/brief/list-tools'
import { NeedsData } from '@/components/brief/needs-data'
import { SeeQuery } from '@/components/brief/see-query'
import { FallsShort } from '@/components/goals/falls-short'
import { ChangeGoalDialog, GoalDialog } from '@/components/goals/goal-dialog'
import { GoalMeter, MeterKey } from '@/components/goals/meter'
import { GoalStamp, byUrgency, goalAmount, goalName, inTrouble } from '@/components/goals/status'
import { action } from '@/components/shared/action'
import { DeleteDialog } from '@/components/shared/delete-dialog'
import { LoadError } from '@/components/shared/load-error'
import { PageHead } from '@/components/shared/page-head'
import { WakingNotice } from '@/components/shared/waking'
import { useDatasets } from '@/hooks/use-datasets'
import { useDeleteGoal, useGoals } from '@/hooks/use-goals'
import { useWorkspace } from '@/hooks/use-workspace'
import type { Goal } from '@/lib/api'
import { cn, shortDate } from '@/lib/utils'

const GoalChart = dynamic(() => import('@/components/goals/goal-chart').then((m) => m.GoalChart), {
  loading: () => <div className="h-[220px]" aria-hidden />,
})

export default function GoalsPage() {
  const { data, isLoading, isError, refetch } = useGoals()
  const { canEdit } = useWorkspace()
  return (
    <div>
      <PageHead
        title="Goals"
        actions={canEdit && Boolean(data?.length) && (
          <GoalDialog><button type="button" className={action()}>Set a goal</button></GoalDialog>
        )}
      >
        What each period is heading for, and how far off this forecast has been before.
      </PageHead>
      <div className="pt-10">
        {isLoading ? (
          <Loading />
        ) : isError && !data ? (
          <LoadError what="your goals" onRetry={() => refetch()} />
        ) : data?.length ? (
          <List goals={data} canEdit={canEdit} />
        ) : (
          <Empty canEdit={canEdit} />
        )}
      </div>
    </div>
  )
}

function Loading() {
  const bar = 'animate-pulse bg-ink/10 motion-reduce:animate-none'
  return (
    <div aria-busy="true" aria-label="Loading your goals">
      <div className="grid gap-x-12 gap-y-6 lg:grid-cols-12">
        <div className="lg:col-span-5">
          <div className={`${bar} h-6 w-40`} />
          <div className={`${bar} mt-4 h-9 w-64`} />
          <div className={`${bar} mt-5 h-10 w-52`} />
          <div className={`${bar} mt-5 h-20 w-full`} />
        </div>
        <div className={`${bar} h-[220px] lg:col-span-7`} />
      </div>
      <WakingNotice pending className="mt-6" />
    </div>
  )
}

const SHOW: Record<string, { label: string; keep: (g: Goal) => boolean }> = {
  '': { label: 'All goals', keep: () => true },
  trouble: { label: 'Behind or missed', keep: inTrouble },
  fine: { label: 'The rest', keep: (g) => !inTrouble(g) },
}

function List({ goals, canEdit }: { goals: Goal[]; canEdit: boolean }) {
  const [search, setSearch] = useState('')
  const [show, setShow] = useState('')
  const wanted = search.trim().toLowerCase()
  // A link to one goal was followed before the goals were here to scroll to.
  useEffect(() => {
    const goal = window.location.hash.startsWith('#goal-') && document.getElementById(window.location.hash.slice(1))
    if (!goal) return
    goal.scrollIntoView()
    goal.focus({ preventScroll: true })
  }, [])
  const shown = byUrgency(goals).filter((g) => SHOW[show].keep(g) && `${goalName(g)} ${g.dataset_name}`.toLowerCase().includes(wanted))
  return (
    <>
      {goals.length >= ENOUGH_TO_FILTER && (
        <div className="mb-10">
          <ListTools
            search={search}
            onSearch={setSearch}
            hint="Revenue, a dataset"
            shown={shown.length}
            total={goals.length}
            choices={[{
              label: 'Show', value: show, onChange: setShow,
              options: Object.entries(SHOW).map(([value, { label }]) => ({ value, label })),
            }]}
          />
        </div>
      )}
      {!shown.length && <NoMatch onClear={() => { setSearch(''); setShow('') }} />}
      <div className="space-y-14">
        {shown.map((g) => <GoalCard key={g.id} goal={g} canEdit={canEdit} />)}
      </div>
    </>
  )
}

/** The range stands beside the total, so the note need not begin with it. */
const withoutRange = (note: string) => note.replace(/^Heading for .*?\.\s+(?=[A-Z])/, '')

function GoalCard({ goal, canEdit }: { goal: Goal; canEdit: boolean }) {
  const [deleting, setDeleting] = useState(false)
  const remove = useDeleteGoal()
  const p = goal.progress
  const measured = p && p.status !== 'broken' ? p : null
  const heading = measured?.low != null && measured.high != null && measured.days_left > 0 ? [measured.low, measured.high] : null
  // Narrower than the line drawn through it, the range cannot be seen.
  const seen = heading && heading[1] - heading[0] > Math.max(goal.target, heading[1]) * 0.03
  return (
    <article id={`goal-${goal.id}`} tabIndex={-1} className="grid scroll-mt-24 outline-none gap-x-12 gap-y-6 border-t border-ink pt-5 first:border-t-0 first:pt-0 lg:grid-cols-12">
      <div className="min-w-0 lg:col-span-5">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <GoalStamp goal={goal} />
          <Link href={`/datasets/${goal.dataset_id}`} className="link break-words text-sm text-ink-mute hover:text-ink">{goal.dataset_name}</Link>
        </div>
        <h2 className="heading-display mt-3 break-words text-3xl">{goalName(goal)}</h2>
        {measured && (
          <div className="mt-4 flex flex-wrap items-end gap-x-10 gap-y-3">
            <p>
              <span className="block text-4xl font-semibold">{goalAmount(goal, measured.so_far)}</span>
              <span className="text-sm text-ink-mute">
                so far, {goal.direction === 'at_most' ? 'of a limit of' : 'of'} {goalAmount(goal, goal.target)}
              </span>
            </p>
            {heading && (
              <p>
                <span className="block text-2xl font-semibold">{goalAmount(goal, heading[0])} to {goalAmount(goal, heading[1])}</span>
                <span className="text-sm text-ink-mute">where it is heading</span>
              </p>
            )}
          </div>
        )}
        <p className={cn('mt-4 max-w-prose leading-relaxed', measured && 'text-sm')}>
          {!p ? 'This goal has not been worked out yet. That happens the next time the data is read.' : heading ? withoutRange(p.note) : p.note}
        </p>
        {(canEdit || inTrouble(goal)) && (
          <div className="mt-5 flex flex-wrap items-center gap-x-3 gap-y-2">
            {inTrouble(goal) && <FallsShort goal={goal} />}
            {canEdit && (
              <>
                <ChangeGoalDialog goal={goal}><button type="button" className={action('small')}>Change goal</button></ChangeGoalDialog>
                <button type="button" onClick={() => setDeleting(true)} className={action('quiet', 'ml-2')}>Delete</button>
              </>
            )}
          </div>
        )}
      </div>
      {measured && (
        <div className="min-w-0 lg:col-span-7">
          <GoalChart goal={goal} progress={measured} />
          <p className="mt-2 text-sm text-ink-mute">
            Data up to {shortDate(measured.as_of)}.
            {heading && (seen ? ' The grey area is the likely range by the end.' : ' The dotted line is where it is heading.')}
          </p>
          <SeeQuery sql={measured.sql} of={goalName(goal)} className="mt-1" />
        </div>
      )}
      <DeleteDialog
        open={deleting}
        onClose={() => setDeleting(false)}
        pending={remove.isPending}
        title="Delete this goal?"
        description="Its progress goes with it. The data stays."
        onConfirm={() => remove.mutate(goal.id, { onSuccess: () => setDeleting(false) })}
      />
    </article>
  )
}

/** Made up, and labelled so. It has the same parts as a real one. */
const EXAMPLE: Goal = {
  id: 'example', dataset_id: '', dataset_name: '', metric: 'revenue', grain: 'month', target: 120_000,
  direction: 'at_least', created_at: '',
  progress: {
    status: 'behind', metric_label: 'Revenue', format: 'number', currency: '',
    period: { start: '2026-07-01', end: '2026-08-01', label: 'July 2026' },
    as_of: '2026-07-18', so_far: 64_200, days_left: 13, pct: 53.5, forecast: 108_900, low: 104_500, high: 113_300,
    replays: 12, sql: '', days: [],
    note: 'Heading for 104,500 to 113,300. Tested on the last 12 months, this method was off by 4% on average. Reaching the goal takes 4,292 a day for the last 13 days; lately it is 3,438.',
  },
}

function Empty({ canEdit }: { canEdit: boolean }) {
  const { data: datasets } = useDatasets()
  const { current } = useWorkspace()
  const noData = datasets?.every((d) => d.eda_status !== 'done') ?? false
  return (
    <div className="grid gap-x-14 gap-y-10 lg:grid-cols-12">
      <div className="lg:col-span-6">
        <h2 className="heading-display text-3xl">No goals yet</h2>
        <p className="mt-3 max-w-lg leading-relaxed text-ink-mute">
          Pick a total, such as revenue or orders, and an amount to reach each week or month. InsightFlow tells you
          when a period falls behind, while there is still time to do something about it.
        </p>
        {noData ? (
          <NeedsData className="mt-6" />
        ) : canEdit ? (
          <GoalDialog><button type="button" className={action('primary', 'mt-6')}>Set a goal</button></GoalDialog>
        ) : current && ( // only once their role is known
          <p className="mt-6">You can read goals here. An editor or admin can set one.</p>
        )}
      </div>
      <figure className="border border-ink bg-paper-card p-6 lg:col-span-6">
        <figcaption className="text-sm text-ink-mute">An example, not your data</figcaption>
        <div className="mt-3 flex flex-wrap items-center justify-between gap-3">
          <p className="heading-display text-2xl">{goalName(EXAMPLE)}</p>
          <GoalStamp goal={EXAMPLE} />
        </div>
        <div className="mt-4"><GoalMeter goal={EXAMPLE} /></div>
        <p className="tabular mt-1 text-sm">64,200 <span className="text-ink-mute">of 120,000</span></p>
        <MeterKey goals={[EXAMPLE]} className="mt-3" />
        <p className="mt-4 text-sm leading-relaxed">{EXAMPLE.progress?.note}</p>
      </figure>
    </div>
  )
}
