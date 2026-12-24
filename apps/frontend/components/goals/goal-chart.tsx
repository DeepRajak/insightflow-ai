'use client'

import { useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'

import { useWidth } from '@/components/charts/use-width'
import { useFirstView } from '@/components/motion/use-first-view'
import type { Goal, GoalProgress } from '@/lib/api'
import { shortDate } from '@/lib/utils'
import { goalAmount, inTrouble } from './status'

const HEIGHT = 220
const PAD = { top: 26, right: 14, bottom: 26, left: 4 }
const DAY = 86_400_000
const dayNumber = (iso: string) => Math.round(Date.parse(`${iso.slice(0, 10)}T00:00:00Z`) / DAY)

/** The running total, the goal line, and the range the period is heading for. */
export function GoalChart({ goal, progress }: { goal: Goal; progress: GoalProgress }) {
  const [ref, width] = useWidth<HTMLDivElement>()
  const [at, setAt] = useState<number | null>(null)
  const drawing = useRef<SVGSVGElement>(null)
  useFirstView(ref, () => drawing.current?.animate(
    [{ clipPath: 'inset(0 100% 0 0)' }, { clipPath: 'inset(0 0 0 0)' }],
    { duration: 1100, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' },
  ))
  const { days, period, low, high, forecast } = progress

  const chart = useMemo(() => {
    if (!days.length || width < 80) return null
    const start = dayNumber(period.start)
    const span = Math.max(1, dayNumber(period.end) - 1 - start)
    const top = Math.max(goal.target, high ?? 0, forecast ?? 0, ...days.map((d) => d.total)) * 1.08 || 1
    const x = (iso: string) => PAD.left + ((dayNumber(iso) - start) / span) * (width - PAD.left - PAD.right)
    const y = (v: number) => HEIGHT - PAD.bottom - (v / top) * (HEIGHT - PAD.top - PAD.bottom)
    const line = days.map((d, i) => `${i ? 'L' : 'M'}${x(d.day).toFixed(1)},${y(d.total).toFixed(1)}`).join('')
    return { x, y, line, end: width - PAD.right }
  }, [days, period, high, forecast, goal.target, width])

  const last = days.length - 1
  const lastDay = new Date((dayNumber(period.end) - 1) * DAY).toISOString()
  const hover = at != null ? days[at] : null

  function onMove(e: PointerEvent<HTMLDivElement>) {
    if (!chart) return
    const px = e.clientX - e.currentTarget.getBoundingClientRect().left
    let best = 0
    days.forEach((d, i) => {
      if (Math.abs(chart.x(d.day) - px) < Math.abs(chart.x(days[best].day) - px)) best = i
    })
    setAt(best)
  }
  function onKey(e: KeyboardEvent) {
    const step = e.key === 'ArrowLeft' ? -1 : e.key === 'ArrowRight' ? 1 : 0
    if (!step) return
    e.preventDefault()
    setAt((i) => Math.min(last, Math.max(0, (i ?? last) + step)))
  }

  const tip = days[last]
  const targetY = chart ? chart.y(goal.target) : 0
  return (
    <div
      ref={ref}
      className="relative touch-pan-y focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink"
      style={{ height: HEIGHT }}
      role="group"
      tabIndex={0}
      aria-label={`${progress.metric_label} adding up through ${period.label}. Use the left and right arrow keys to read each day.`}
      onPointerMove={onMove}
      onPointerDown={onMove}
      // A finger leaves as soon as it lifts. What it touched stays until the reader scrolls or taps elsewhere.
      onPointerLeave={(e) => e.pointerType !== 'touch' && setAt(null)}
      onPointerCancel={() => setAt(null)}
      onKeyDown={onKey}
      onBlur={() => setAt(null)}
    >
      {chart && tip && (
        <svg ref={drawing} data-motion width={width} height={HEIGHT} aria-hidden>
          <line x1={PAD.left} x2={chart.end} y1={chart.y(0)} y2={chart.y(0)} stroke="#0A0A0A" strokeOpacity={0.45} />
          {low != null && high != null && (
            <path
              d={`M${chart.x(tip.day)},${chart.y(tip.total)}L${chart.end},${chart.y(high)}L${chart.end},${chart.y(low)}Z`}
              fill="#8A8375"
              fillOpacity={0.28}
            />
          )}
          {forecast != null && progress.days_left > 0 && (
            <line
              x1={chart.x(tip.day)} y1={chart.y(tip.total)} x2={chart.end} y2={chart.y(forecast)}
              stroke="#605A4D" strokeWidth={2} strokeDasharray="3 5"
            />
          )}
          <line x1={PAD.left} x2={chart.end} y1={targetY} y2={targetY} stroke={inTrouble(goal) ? '#D2391E' : '#0A0A0A'} strokeWidth={1.5} />
          <text x={PAD.left} y={targetY - 7} className="tabular fill-ink text-xs font-semibold">
            {goal.direction === 'at_most' ? 'Limit' : 'Goal'} {goalAmount(goal, goal.target, true)}
          </text>
          <path d={chart.line} fill="none" stroke="#0A0A0A" strokeWidth={2.5} strokeLinejoin="round" strokeLinecap="round" />
          <circle cx={chart.x(tip.day)} cy={chart.y(tip.total)} r={5} fill="#0A0A0A" stroke="#FAF7F2" strokeWidth={2} />
          {hover && (
            <>
              <line x1={chart.x(hover.day)} x2={chart.x(hover.day)} y1={PAD.top - 12} y2={chart.y(0)} stroke="#0A0A0A" strokeOpacity={0.4} />
              <circle cx={chart.x(hover.day)} cy={chart.y(hover.total)} r={4} fill="#0A0A0A" stroke="#FAF7F2" strokeWidth={2} />
            </>
          )}
          <text x={PAD.left} y={HEIGHT - 6} className="fill-ink-mute text-xs">{shortDate(period.start)}</text>
          <text x={chart.end} y={HEIGHT - 6} textAnchor="end" className="fill-ink-mute text-xs">{shortDate(lastDay)}</text>
        </svg>
      )}
      {chart && hover && at != null && (
        <div
          className="pointer-events-none absolute top-0 z-10 whitespace-nowrap border border-ink bg-paper-card px-3 py-2 text-xs shadow-[3px_3px_0_#0A0A0A]"
          style={chart.x(hover.day) > width / 2 ? { right: width - chart.x(hover.day) + 12 } : { left: chart.x(hover.day) + 12 }}
        >
          <div className="tabular text-sm font-semibold text-ink">{goalAmount(goal, hover.total)}</div>
          <div className="text-ink-mute">
            by {shortDate(hover.day)}, {goalAmount(goal, hover.total - (at ? days[at - 1].total : 0))} that day
          </div>
        </div>
      )}
      <span className="sr-only" aria-live="polite">
        {hover ? `${goalAmount(goal, hover.total)} by ${shortDate(hover.day)}` : ''}
      </span>
    </div>
  )
}
