'use client'

import { useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from 'react'

import { useWidth } from '@/components/charts/use-width'
import { useFirstView } from '@/components/motion/use-first-view'
import type { InvestigationResult } from '@/lib/api'
import { formatChange, formatMeasure, shortDate } from '@/lib/utils'

const HEIGHT = 260
const PAD = { top: 28, right: 20, bottom: 28, left: 56 }

/** Round steps for an axis that starts at zero, so a drop is never exaggerated. */
function ticks(max: number, min: number): number[] {
  const range = max - Math.min(0, min) || 1
  const raw = range / 4
  const power = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= raw) ?? raw
  const out: number[] = []
  for (let v = min < 0 ? Math.floor(min / step) * step : 0; v < max + step; v += step) out.push(v)
  return out
}

/** The measure over time, with the two periods being compared marked on it. */
export function SeriesChart({ result }: { result: InvestigationResult }) {
  const { scope, series } = result
  const [ref, width] = useWidth<HTMLDivElement>()
  const [at, setAt] = useState<number | null>(null)
  const path = useRef<SVGPathElement>(null)
  // The gap is longer than the line, or its round end would show before the drawing starts.
  useFirstView(ref, () => path.current?.animate(
    [{ strokeDasharray: '1px 2px', strokeDashoffset: '1px' }, { strokeDasharray: '1px 2px', strokeDashoffset: '0px' }],
    { duration: 1400, easing: 'cubic-bezier(0.22, 1, 0.36, 1)' },
  ))

  const chart = useMemo(() => {
    const points = series.filter((p) => p.value != null) as Array<{ period: string; value: number; unfinished?: boolean }>
    if (points.length < 2 || width < 80) return null
    const values = points.map((p) => p.value)
    const lines = ticks(Math.max(...values, 0), Math.min(...values))
    const low = lines[0]
    const high = lines[lines.length - 1]
    const x = (i: number) => PAD.left + (i / (points.length - 1)) * (width - PAD.left - PAD.right)
    const y = (v: number) => HEIGHT - PAD.bottom - ((v - low) / (high - low || 1)) * (HEIGHT - PAD.top - PAD.bottom)
    const place = (p: { value: number }, i: number) => `${x(i).toFixed(1)},${y(p.value).toFixed(1)}`
    const all = points.map(place)
    const open = points[points.length - 1].unfinished
    return {
      points, lines, x, y,
      line: `M${(open ? all.slice(0, -1) : all).join('L')}`,
      // A period still being filled is drawn dashed, so it does not read as a collapse.
      unfinished: open ? `M${all.slice(-2).join('L')}` : null,
    }
  }, [series, width])

  if (series.filter((p) => p.value != null).length < 2) return null
  const fmt = (v: number, compact = false) => formatMeasure(v, scope.format, scope.currency, { compact })
  const last = (chart?.points.length ?? 1) - 1
  const current = chart?.points.findIndex((p) => p.period === scope.current.start) ?? -1
  const baseline = chart?.points.findIndex((p) => p.period === scope.baseline.start) ?? -1

  function onMove(e: PointerEvent<HTMLDivElement>) {
    if (!chart) return
    const px = e.clientX - e.currentTarget.getBoundingClientRect().left
    const share = (px - PAD.left) / (width - PAD.left - PAD.right)
    setAt(Math.round(Math.min(1, Math.max(0, share)) * last))
  }
  function onKey(e: KeyboardEvent) {
    const step = e.key === 'ArrowLeft' ? -1 : e.key === 'ArrowRight' ? 1 : 0
    if (!step) return
    e.preventDefault()
    setAt((i) => Math.min(last, Math.max(0, (i ?? last) + step)))
  }

  const hover = chart && at != null ? chart.points[at] : null
  const before = chart && at ? chart.points[at - 1] : null
  const name = `${scope.metric_label} by ${scope.grain}`

  return (
    <figure>
      <figcaption className="text-sm text-ink-mute">
        {name}
        {chart?.unfinished && `. The last ${scope.grain} is not finished, so it is dashed.`}
      </figcaption>
      <div
        ref={ref}
        className="relative mt-2 touch-pan-y focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink"
        style={{ height: HEIGHT }}
        role="group"
        tabIndex={0}
        aria-label={`${name}. Use the left and right arrow keys to read each ${scope.grain}.`}
        onPointerMove={onMove}
        onPointerDown={onMove}
        // A finger leaves as soon as it lifts. What it touched stays until the reader scrolls or taps elsewhere.
        onPointerLeave={(e) => e.pointerType !== 'touch' && setAt(null)}
        onPointerCancel={() => setAt(null)}
        onKeyDown={onKey}
        onBlur={() => setAt(null)}
      >
        {chart && (
          <svg width={width} height={HEIGHT} aria-hidden>
            {chart.lines.map((v) => (
              <g key={v}>
                <line x1={PAD.left} x2={width - PAD.right} y1={chart.y(v)} y2={chart.y(v)} stroke="#0A0A0A" strokeOpacity={v === 0 ? 0.45 : 0.1} />
                <text x={PAD.left - 10} y={chart.y(v)} dy="0.32em" textAnchor="end" className="tabular fill-ink-mute text-xs">
                  {fmt(v, true)}
                </text>
              </g>
            ))}
            {[...new Set([0, Math.floor(last / 2), last])].map((i) => (
              <text
                key={i}
                x={chart.x(i)}
                y={HEIGHT - 8}
                textAnchor={i === 0 ? 'start' : i === last ? 'end' : 'middle'}
                className="fill-ink-mute text-xs"
              >
                {shortDate(chart.points[i].period, scope.grain)}
              </text>
            ))}
            {chart.unfinished && <path d={chart.unfinished} fill="none" stroke="#8A8375" strokeWidth={2} strokeDasharray="3 5" />}
            <path
              ref={path}
              d={chart.line}
              pathLength={1}
              className="print:![stroke-dasharray:none]"
              fill="none"
              stroke="#0A0A0A"
              strokeWidth={2}
              strokeLinejoin="round"
              strokeLinecap="round"
            />
            {at != null && (
              <line x1={chart.x(at)} x2={chart.x(at)} y1={PAD.top - 12} y2={HEIGHT - PAD.bottom} stroke="#0A0A0A" strokeOpacity={0.4} />
            )}
            {baseline >= 0 && (
              <circle cx={chart.x(baseline)} cy={chart.y(chart.points[baseline].value)} r={5} fill="#0A0A0A" stroke="#FAF7F2" strokeWidth={2} />
            )}
            {current >= 0 && (
              <circle cx={chart.x(current)} cy={chart.y(chart.points[current].value)} r={6} fill="#D2391E" stroke="#FAF7F2" strokeWidth={2} />
            )}
            {at != null && hover && at !== current && at !== baseline && (
              <circle cx={chart.x(at)} cy={chart.y(hover.value)} r={4} fill="#0A0A0A" stroke="#FAF7F2" strokeWidth={2} />
            )}
          </svg>
        )}
        {chart && hover && at != null && (
          <div
            className="pointer-events-none absolute top-0 z-10 whitespace-nowrap border border-ink bg-paper-card px-3 py-2 text-xs shadow-[3px_3px_0_#0A0A0A]"
            style={at > last / 2 ? { right: width - chart.x(at) + 12 } : { left: chart.x(at) + 12 }}
          >
            <div className="tabular text-sm font-semibold text-ink">{fmt(hover.value)}</div>
            <div className="text-ink-mute">
              {scope.grain === 'week' ? 'Week of ' : ''}
              {shortDate(hover.period, scope.grain)}
              {hover.unfinished && ', not finished yet'}
              {!hover.unfinished && before && before.value !== 0 &&
                `, ${formatChange(((hover.value - before.value) / Math.abs(before.value)) * 100)}`}
            </div>
          </div>
        )}
        <span className="sr-only" aria-live="polite">
          {hover ? `${shortDate(hover.period, scope.grain)}: ${fmt(hover.value)}` : ''}
        </span>
      </div>
    </figure>
  )
}
