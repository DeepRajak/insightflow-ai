import type { SeriesPoint } from '@/lib/api'

/** Shape only: no axis, no labels. The numbers beside it carry the values. */
export function Sparkline({
  points,
  emphasis = false,
  width = 132,
  height = 36,
}: {
  points: SeriesPoint[]
  emphasis?: boolean
  width?: number
  height?: number
}) {
  const values = points.map((p) => p.value).filter((v): v is number => v != null)
  if (values.length < 3) return null
  const low = Math.min(...values)
  const range = Math.max(...values) - low || 1
  const pad = 6
  const x = (i: number) => pad + (i / (values.length - 1)) * (width - pad * 2)
  const y = (v: number) => height - pad - ((v - low) / range) * (height - pad * 2)
  return (
    <svg width={width} height={height} viewBox={`0 0 ${width} ${height}`} aria-hidden className="block max-w-full">
      <polyline
        points={values.map((v, i) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ')}
        fill="none"
        stroke="#605A4D"
        strokeWidth={2}
        strokeLinejoin="round"
        strokeLinecap="round"
      />
      <circle
        cx={x(values.length - 1)}
        cy={y(values[values.length - 1])}
        r={4}
        fill={emphasis ? '#D2391E' : '#0A0A0A'}
        stroke="#FFFEFB"
        strokeWidth={2}
      />
    </svg>
  )
}
