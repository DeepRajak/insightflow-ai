import type { Goal, GoalStatus } from '@/lib/api'
import { cn, formatMeasure } from '@/lib/utils'

const LABEL: Record<GoalStatus, string> = {
  met: 'Reached',
  missed: 'Missed',
  on_track: 'On track',
  close: 'Too close to call',
  behind: 'Behind',
  likely: 'Heading there',
  unlikely: 'Heading short',
  waiting: 'No forecast yet',
  broken: 'Cannot be measured',
}
const TROUBLE = new Set<GoalStatus>(['missed', 'behind', 'unlikely'])

export function GoalStamp({ goal }: { goal: Goal }) {
  const status = goal.progress?.status ?? 'waiting'
  const limit = goal.direction === 'at_most'
  const text =
    limit && status === 'met' ? 'Kept'
    : limit && (status === 'behind' || status === 'unlikely') ? 'Heading over'
    : limit && status === 'likely' ? 'Heading under'
    : limit && status === 'missed' ? 'Over the limit'
    : LABEL[status]
  return (
    <span
      className={cn(
        'inline-block whitespace-nowrap border-2 px-2 py-0.5 text-xs font-semibold',
        TROUBLE.has(status) ? 'border-vermillion text-vermillion-ink' : status === 'waiting' || status === 'broken' ? 'border-ink/40 text-ink-mute' : 'border-ink text-ink',
      )}
    >
      {text}
    </span>
  )
}

/** Where one goal stands on the goals page. */
export const goalHref = (id?: string) => (id ? `/goals#goal-${id}` : '/goals')

export const inTrouble = (goal: Goal) => TROUBLE.has(goal.progress?.status ?? 'waiting')

/** "Revenue, July 2026" */
export function goalName(goal: Goal): string {
  const p = goal.progress
  return p?.metric_label ? `${p.metric_label}, ${p.period.label}` : `A goal on ${goal.dataset_name}`
}

export function goalAmount(goal: Goal, value: number, compact = false): string {
  const p = goal.progress
  return formatMeasure(value, p?.format ?? 'number', p?.currency ?? '', { compact })
}

/** Trouble first: that is what a goal is for. */
const URGENCY: GoalStatus[] = ['missed', 'behind', 'unlikely', 'close', 'broken', 'likely', 'on_track', 'met', 'waiting']

export function byUrgency(goals: Goal[]): Goal[] {
  const at = (g: Goal) => URGENCY.indexOf(g.progress?.status ?? 'waiting')
  return [...goals].sort((a, b) => at(a) - at(b))
}
