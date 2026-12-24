'use client'

import type { ReactElement } from 'react'
import { Customized, Line, LineChart as RLineChart } from 'recharts'

import { DASHES, grid, inParts, tooltip, xAxis, yAxis, zeroLine, type DrawProps } from './cartesian'
import type { Series } from './plan'
import { CARD, INK } from './types'

const GAP = 16
const LONGEST = 15

export default function LineChart({ plan, width, height }: DrawProps) {
  const { series, partial } = plan
  const data = inParts(plan)
  // Beside four lines or fewer there is room for the names, which saves going back to the legend.
  const named = series.length > 1 && series.length <= 4 && width >= 520
  const room = 24 + 8 * Math.min(LONGEST, Math.max(...series.map((s) => s.label.length)))
  const few = data.length <= 31
  // A point with a gap on both sides has no line to belong to, so it gets a dot.
  const isAlone = (key: string, i: number) => data[i]?.[key] != null && data[i - 1]?.[key] == null && data[i + 1]?.[key] == null
  const lonely = (key: string) => data.some((_, i) => isAlone(key, i))
  const isPart = (i: number) => partial.includes(data[i]?.x)
  const stroke = (colour: string) => ({ type: 'linear', stroke: colour, strokeWidth: 2, dot: false, activeDot: false, isAnimationActive: false } as const)
  return (
    <RLineChart width={width} height={height} data={data} margin={{ top: 10, right: named ? room : 16, left: 0, bottom: 0 }}>
      {grid}
      {xAxis(plan)}
      {yAxis(plan)}
      {zeroLine(plan)}
      {tooltip(plan)}
      {partial.length > 0 && series.map((s) => <Line key={`${s.key} part`} dataKey={`${s.key} part`} strokeDasharray={DASHES} {...stroke(s.colour)} />)}
      {partial.length > 0 && series.map((s) => <Line key={`${s.key} whole`} dataKey={`${s.key} whole`} strokeLinejoin="round" {...stroke(s.colour)} />)}
      {series.map((s) => (
        <Line
          key={s.key}
          type="linear"
          dataKey={s.key}
          name={s.label}
          // With a period cut short the two lines above are the line, and this one only adds the points.
          stroke={partial.length ? 'none' : s.colour}
          strokeWidth={2}
          strokeLinecap="round"
          strokeLinejoin="round"
          // A missing figure leaves a gap. Joining across it would invent one.
          connectNulls={false}
          isAnimationActive={false}
          dot={(few || lonely(s.key)) && ((p: { cx?: number; cy?: number; index: number }): ReactElement<SVGElement> =>
            p.cy == null || !(few || isAlone(s.key, p.index))
              ? <g key={p.index} />
              : isPart(p.index)
                ? <circle key={p.index} cx={p.cx} cy={p.cy} r={3} fill={CARD} stroke={s.colour} strokeWidth={1.5} />
                : <circle key={p.index} cx={p.cx} cy={p.cy} r={3.5} fill={s.colour} stroke={CARD} strokeWidth={1.5} />)}
          activeDot={{ r: 5, fill: s.colour, stroke: CARD, strokeWidth: 2 }}
        />
      ))}
      {named && <Customized component={<EndNames series={series} height={height} />} />}
    </RLineChart>
  )
}

interface Drawn {
  item?: { props?: { dataKey?: unknown } }
  props?: { points?: Array<{ x: number; y: number | null }> }
}

/** Each line's name at its last point. Names that would overlap move apart and keep a thin line to their own. */
function EndNames({ series, height, formattedGraphicalItems }: { series: Series[]; height: number; formattedGraphicalItems?: Drawn[] }) {
  const ends = series.flatMap((s) => {
    const points = formattedGraphicalItems?.find((g) => g.item?.props?.dataKey === s.key)?.props?.points ?? []
    const last = points.filter((p) => p.y != null).pop()
    return last ? [{ s, x: last.x, at: last.y as number, y: last.y as number }] : []
  }).sort((a, b) => a.at - b.at)
  const right = Math.max(...ends.map((e) => e.x), 0)
  ends.forEach((e, i) => { if (i) e.y = Math.max(e.y, ends[i - 1].y + GAP) })
  const over = (ends[ends.length - 1]?.y ?? 0) - (height - 34)
  if (over > 0) for (const e of ends) e.y -= over
  return (
    <g>
      {ends.map((e) => (
        <g key={e.s.key}>
          <path d={`M${e.x + 6} ${e.at}L${right + 14} ${e.y}`} stroke={e.s.colour} strokeWidth={1} fill="none" />
          <text x={right + 18} y={e.y} dy="0.32em" fontSize={13} fill={INK}>
            {e.s.label.length > LONGEST ? `${e.s.label.slice(0, LONGEST - 1).trimEnd()}…` : e.s.label}
          </text>
        </g>
      ))}
    </g>
  )
}
