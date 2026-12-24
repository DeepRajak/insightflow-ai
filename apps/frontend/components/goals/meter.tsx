import type { Goal } from '@/lib/api'
import { cn } from '@/lib/utils'
import { goalAmount, inTrouble } from './status'

/** What is in, where it is heading, and the goal, on one line. For places too small for the chart. */
export function GoalMeter({ goal }: { goal: Goal }) {
  const p = goal.progress
  if (!p || p.so_far == null) return null
  const high = p.high ?? p.forecast ?? p.so_far
  const top = Math.max(goal.target, high, p.so_far) * 1.04
  const at = (v: number) => `${Math.max(0, Math.min(100, (v / top) * 100))}%`
  return (
    <div
      className="relative h-5"
      role="img"
      aria-label={`${goalAmount(goal, p.so_far)} so far, ${p.low != null && p.high != null ? `heading for ${goalAmount(goal, p.low)} to ${goalAmount(goal, p.high)}, ` : ''}against ${goalAmount(goal, goal.target)}`}
    >
      <div className="absolute inset-x-0 top-1.5 h-2 bg-ink/10" />
      {p.low != null && p.high != null && (
        <div className="absolute top-1.5 h-2 bg-ink/25" style={{ left: at(p.low), width: `calc(${at(p.high)} - ${at(p.low)})` }} />
      )}
      <div className="absolute left-0 top-1.5 h-2 bg-ink" style={{ width: at(p.so_far) }} />
      <div className={cn('absolute inset-y-0 w-0.5', inTrouble(goal) ? 'bg-vermillion' : 'bg-ink')} style={{ left: at(goal.target) }} />
    </div>
  )
}

/** Says once what the parts of the bars above or below it are. */
export function MeterKey({ goals, className }: { goals: Goal[]; className?: string }) {
  const behind = goals.some(inTrouble)
  return (
    <p className={cn('flex flex-wrap gap-x-5 gap-y-1 text-sm text-ink-mute', className)}>
      <span className="inline-flex items-center gap-2"><i className="h-2 w-4 bg-ink" /> So far</span>
      {goals.some((g) => g.progress?.low != null && g.progress.high != null) && (
        <span className="inline-flex items-center gap-2"><i className="h-2 w-4 bg-ink/35" /> Where it is heading</span>
      )}
      <span className="inline-flex items-center gap-2"><i className={cn('h-4 w-0.5', behind ? 'bg-vermillion' : 'bg-ink')} /> The goal or limit{behind && ', red when it is behind or missed'}</span>
    </p>
  )
}
