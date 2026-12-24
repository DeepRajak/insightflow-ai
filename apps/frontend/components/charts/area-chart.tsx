'use client'

import { Area, AreaChart as RAreaChart } from 'recharts'

import { DASHES, grid, inParts, tooltip, xAxis, yAxis, zeroLine, type DrawProps } from './cartesian'
import { CARD, INK } from './types'

/** One series over time. Several are drawn as lines, because filled areas hide each other. */
export default function AreaChart({ plan, width, height }: DrawProps) {
  const cut = plan.partial.length > 0
  const edge = { type: 'linear', stroke: INK, strokeWidth: 2, fill: 'none', activeDot: false, isAnimationActive: false } as const
  return (
    <RAreaChart width={width} height={height} data={inParts(plan)} margin={{ top: 10, right: 16, left: 0, bottom: 0 }}>
      {grid}
      {xAxis(plan)}
      {yAxis(plan)}
      {zeroLine(plan)}
      {tooltip(plan)}
      {cut && <Area dataKey="s0 part" strokeDasharray={DASHES} {...edge} />}
      {cut && <Area dataKey="s0 whole" {...edge} />}
      <Area
        type="linear"
        dataKey="s0"
        // With a period cut short the two lines above are the edge, and this is only the filling.
        stroke={cut ? 'none' : INK}
        strokeWidth={2}
        fill={INK}
        fillOpacity={0.1}
        connectNulls={false}
        isAnimationActive={false}
        activeDot={{ r: 5, fill: INK, stroke: CARD, strokeWidth: 2 }}
      />
    </RAreaChart>
  )
}
