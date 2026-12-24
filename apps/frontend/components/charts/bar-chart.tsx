'use client'

import { Bar, BarChart as RBarChart, Cell } from 'recharts'

import { DASHES, grid, tooltip, xAxis, yAxis, zeroLine, type DrawProps } from './cartesian'

/** Upright bars, for places that have an order: dates, years, ranges. Names are drawn by name-bars. */
export default function BarChart({ plan, width, height }: DrawProps) {
  const touching = plan.form === 'histogram'
  return (
    <RBarChart
      width={width}
      height={height}
      data={plan.data}
      margin={{ top: 10, right: 8, left: 0, bottom: 0 }}
      barCategoryGap={touching ? 1 : '20%'}
      barGap={2}
    >
      {grid}
      {xAxis(plan, true)}
      {yAxis(plan)}
      {tooltip(plan, true)}
      {plan.series.map((s) => (
        <Bar key={s.key} dataKey={s.key} name={s.label} fill={s.colour} {...(touching ? {} : { maxBarSize: 44 })} isAnimationActive={false}>
          {/* A period the data covers only in part is an outline, so it does not read as a fall. */}
          {plan.partial.length > 0 && plan.data.map((r) => (
            <Cell key={r.x} {...(plan.partial.includes(r.x) ? { fill: s.colour, fillOpacity: 0.12, stroke: s.colour, strokeDasharray: DASHES } : {})} />
          ))}
        </Bar>
      ))}
      {zeroLine(plan)}
    </RBarChart>
  )
}
