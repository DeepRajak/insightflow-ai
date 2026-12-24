'use client'

import { useRef } from 'react'

import type { InvestigationResult, SegmentChange, Split } from '@/lib/api'
import { useFirstView } from '@/components/motion/use-first-view'
import { cn, formatChange, formatMeasure } from '@/lib/utils'

/**
 * How much of the change each segment carries. A table whose middle column is a bar, so
 * every value is readable without hovering. Red marks the segment the story follows.
 */
export function ContributionChart({
  split,
  scope,
  focus,
}: {
  split: Split
  scope: InvestigationResult['scope']
  focus?: string
}) {
  const rows = split.segments.map((s) => ({ ...s, name: String(s.segment) }))
  const all = [...rows.map((r) => r.contribution), split.other || 0]
  const low = Math.min(0, ...all)
  const high = Math.max(0, ...all)
  const range = high - low || 1
  const whole = rows.some((r) => Math.max(Math.abs(r.current ?? 0), Math.abs(r.baseline ?? 0)) >= 1000)
  const place = { zero: (-low / range) * 100, range }
  const fmt = (v: number | null, signed = false) => formatMeasure(v, scope.format, scope.currency, { signed, whole })

  return (
    <table className="w-full table-fixed text-sm">
      <caption className="pb-3 text-left text-sm text-ink-mute">
        Change in {scope.metric_label.toLowerCase()} by {split.label.toLowerCase()}
        {split.within?.length ? `, within ${split.within.map((w) => w.segment).join(' / ')}` : ''}
      </caption>
      <thead className="sr-only md:not-sr-only">
        <tr className="border-b border-ink/20 text-left text-xs text-ink-mute md:table-row">
          <th scope="col" className="w-[26%] py-2 pr-3 font-normal">{split.label}</th>
          <th scope="col" className="py-2 font-normal"><span className="sr-only">Bar</span></th>
          <th scope="col" className="w-[84px] py-2 pl-3 text-right font-normal">Change</th>
          <th scope="col" className="hidden w-[168px] py-2 pl-3 text-right font-normal md:table-cell">Before and after</th>
          <th scope="col" className="hidden w-[84px] py-2 pl-3 text-right font-normal md:table-cell">Percent</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => {
          const red = r.name === focus
          return (
            <tr key={r.name} className="border-b border-ink/10">
              <th scope="row" className={cn('w-[30%] truncate py-3 pr-3 text-left font-normal md:w-[26%]', red && 'font-semibold')} title={r.name}>
                {r.name}
              </th>
              <td><Bar value={r.contribution} red={red} {...place} /></td>
              <td className={cn('tabular w-[84px] py-3 pl-3 text-right', red && 'font-semibold')}>{fmt(r.contribution, true)}</td>
              <td className="tabular hidden py-3 pl-3 text-right text-ink-mute md:table-cell">
                {fmt(r.baseline)} to {fmt(r.current)}
              </td>
              <td className="tabular hidden py-3 pl-3 text-right text-ink-mute md:table-cell">
                {percent(r)}
              </td>
            </tr>
          )
        })}
        {Math.abs(split.other || 0) > range * 0.001 && split.segment_count > rows.length && (
          <tr className="border-b border-ink/10 text-ink-mute">
            <th scope="row" className="py-3 pr-3 text-left font-normal">{split.segment_count - rows.length} others</th>
            <td><Bar value={split.other} {...place} /></td>
            <td className="tabular py-3 pl-3 text-right">{fmt(split.other, true)}</td>
            <td className="hidden md:table-cell" />
            <td className="hidden md:table-cell" />
          </tr>
        )}
      </tbody>
    </table>
  )
}

/** A part that was not there before has no percentage, and neither does one that is not there now. */
function percent({ current, baseline, change_pct }: SegmentChange): string {
  if (!current && baseline) return 'gone'
  return change_pct == null && current ? 'new' : formatChange(change_pct ?? 0)
}

/** Grows from the zero line when its row first comes into view. Complete until then, and in print. */
export function Bar({ value, red, zero, range }: { value: number; red?: boolean; zero: number; range: number }) {
  const row = useRef<HTMLSpanElement>(null)
  const bar = useRef<HTMLSpanElement>(null)
  useFirstView(row, () => bar.current?.animate(
    [{ transform: 'scaleX(0)' }, { transform: 'scaleX(1)' }],
    { duration: 700, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' },
  ))
  return (
    <span ref={row} className="relative block h-5" aria-hidden>
      <span className="absolute -inset-y-2 w-px bg-ink/50" style={{ left: `${zero}%` }} />
      <span
        ref={bar}
        data-motion
        className={cn(
          'absolute inset-y-0',
          red ? 'bg-vermillion' : 'bg-[#8A8375]',
          value < 0 ? 'origin-right' : 'origin-left',
        )}
        style={{
          left: `${value < 0 ? zero + (value / range) * 100 : zero}%`,
          width: `${(Math.abs(value) / range) * 100}%`,
        }}
      />
    </span>
  )
}
