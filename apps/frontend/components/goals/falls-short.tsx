'use client'

import { action } from '@/components/shared/action'
import { useStartInvestigation } from '@/hooks/use-investigations'
import type { Goal } from '@/lib/api'
import { goalName } from './status'

/** Looks into the newest whole week of a month goal, or the newest whole day of a week goal. */
export function FallsShort({ goal, look = 'small', className }: { goal: Goal; look?: 'small' | 'quiet'; className?: string }) {
  const start = useStartInvestigation()
  const starting = start.isPending || start.isSuccess
  // A limit is not fallen short of.
  const label = goal.direction === 'at_most' ? 'See where it goes over' : 'See where it falls short'
  return (
    <button
      type="button"
      onClick={() => start.mutate({ dataset_id: goal.dataset_id, metric: goal.metric, grain: goal.grain === 'month' ? 'week' : 'day' })}
      disabled={starting}
      className={action(look, className)}
    >
      {starting ? 'Starting…' : label}
      <span className="sr-only">, {goalName(goal)}</span>
    </button>
  )
}
