'use client'

import { Scatter, ScatterChart as RScatterChart, ZAxis } from 'recharts'

import { grid, pointTooltip, xAxis, yAxis, type DrawProps } from './cartesian'
import { SHAPES } from './series'
import { CARD } from './types'

export default function ScatterChart({ plan, width, height }: DrawProps) {
  const many = plan.data.length > 300
  return (
    <RScatterChart width={width} height={height} margin={{ top: 10, right: 16, left: 0, bottom: 0 }}>
      {grid}
      {xAxis(plan)}
      {yAxis(plan)}
      <ZAxis range={[48, 48]} />
      {pointTooltip(plan)}
      {plan.series.map((s, i) => (
        <Scatter
          key={s.key}
          name={s.label}
          data={plan.series.length > 1 ? plan.data.filter((r) => r.group === s.key) : plan.data}
          shape={SHAPES[i] ?? 'circle'}
          fill={s.colour}
          fillOpacity={many ? 0.45 : 0.8}
          stroke={CARD}
          strokeWidth={many ? 0 : 1}
          isAnimationActive={false}
        />
      ))}
    </RScatterChart>
  )
}
