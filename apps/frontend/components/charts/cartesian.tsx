'use client'

/** What the recharts drawings share: axes, grid and tooltip. Only loaded together with one of them. */
import type { ReactNode } from 'react'
import { CartesianGrid, ReferenceLine, Tooltip, XAxis, YAxis, type TooltipProps } from 'recharts'

import type { Plan } from './plan'
import { columnName, fullNumber, isCode, tickNumbers } from './shared-styles'
import { INK, INK_MUTE } from './types'

export interface DrawProps {
  plan: Plan
  width: number
  height: number
}

const TICK = { fontSize: 13, fill: INK_MUTE }

export const grid = <CartesianGrid stroke={INK} strokeOpacity={0.1} vertical={false} />

/** Drawn over the bars, so which side of zero a bar is on can be seen. */
export const zeroLine = (plan: Plan) =>
  plan.data.some((r) => plan.series.some((s) => ((r[s.key] as number | null) ?? 0) < 0))
    ? <ReferenceLine y={0} stroke={INK} strokeOpacity={0.6} />
    : null

/**
 * Dates and numbers sit where they belong on a real scale. Names, and all bars, get equal room.
 * Recharts reads a prop set to undefined as "no default", so optional ones are left out instead.
 */
export function xAxis(plan: Plan, bars = false) {
  const measured = !bars && typeof plan.data[0]?.x === 'number'
  const at = measured ? plan.data.map((r) => r.x as number) : []
  const write = !measured || plan.dated ? plan.labels.short : isCode(plan.x, at) ? String : tickNumbers(at, plan.x)
  // Labels go on real points, not between them. A scatter has too many for that.
  const ticks = plan.form !== 'scatter' ? at : plan.dated ? spread(at) : null
  return (
    <XAxis
      dataKey="x"
      {...(measured ? { type: 'number' as const, domain: ticks ? ['dataMin', 'dataMax'] : ['auto', 'auto'] } : {})}
      {...(measured && plan.dated ? { scale: 'time' as const } : {})}
      {...(measured && ticks ? { ticks } : {})}
      interval="equidistantPreserveStart"
      minTickGap={16}
      tickFormatter={write}
      tick={TICK}
      tickLine={false}
      axisLine={{ stroke: INK, strokeOpacity: 0.4 }}
    />
  )
}

/** Five days, evenly apart, from the first to the last. */
function spread(at: number[]): number[] {
  const low = Math.min(...at)
  const step = (Math.max(...at) - low) / 4
  return step ? [0, 1, 2, 3, 4].map((i) => low + step * i) : [low]
}

/** How a line to or from a period the data only partly covers is drawn, as on the investigation page. */
export const DASHES = '3 5'

/**
 * The rows with each line in two parts: `s0 whole`, and `s0 part` for the stretches that touch a period
 * the data covers only in part.
 */
export function inParts({ data, series, partial }: Plan): Plan['data'] {
  if (!partial.length) return data
  const isPart = (i: number) => data[i] !== undefined && partial.includes(data[i].x)
  return data.map((row, i) => {
    const near = isPart(i) || isPart(i - 1) || isPart(i + 1)
    return Object.assign({}, row, ...series.map(({ key }) => ({
      [`${key} whole`]: isPart(i) ? null : row[key],
      [`${key} part`]: near ? row[key] : null,
    })))
  })
}

export function yAxis(plan: Plan) {
  const scatter = plan.form === 'scatter'
  const keys = scatter ? ['s0'] : plan.series.map((s) => s.key)
  const present = plan.data.flatMap((r) => keys.map((k) => r[k])).filter((v): v is number => typeof v === 'number')
  const write = tickNumbers(present, plan.y)
  const longest = present.length ? Math.max(write(Math.max(...present)).length, write(Math.min(...present)).length) : 1
  return (
    <YAxis
      // Everything but a scatter starts at zero, so a drop is never exaggerated.
      {...(scatter ? { dataKey: 's0', domain: ['auto', 'auto'] } : {})}
      type="number"
      allowDecimals={!present.every(Number.isInteger)}
      tickFormatter={write}
      tick={TICK}
      tickLine={false}
      axisLine={false}
      width={Math.min(76, Math.max(40, 14 + longest * 7.5))}
    />
  )
}

export function TipBox({ title, rows }: { title?: string; rows: Array<{ colour?: string; name: string; value: ReactNode }> }) {
  return (
    <div className="max-w-72 border border-ink bg-paper-card px-3 py-2 text-xs shadow-[3px_3px_0_#0A0A0A]">
      {title && <p className="mb-1 font-semibold">{title}</p>}
      {rows.map((r, i) => (
        <p key={i} className="flex items-center gap-2">
          {r.colour && <span aria-hidden className="h-2.5 w-2.5 shrink-0" style={{ background: r.colour }} />}
          <span className="min-w-0 truncate text-ink-mute">{r.name}</span>
          <span className="tabular ml-auto pl-3 font-semibold">{r.value}</span>
        </p>
      ))}
    </div>
  )
}

/** Every series at one place, in the order of the legend. */
function PlaceTip({ plan, active, payload }: TooltipProps<number, string> & { plan: Plan }) {
  const row = payload?.[0]?.payload as Plan['data'][number] | undefined
  if (!active || !row) return null
  return (
    <TipBox
      title={`${plan.labels.full(row.x)}${plan.partial.includes(row.x) ? ', only in part' : ''}`}
      rows={plan.series.map((s) => ({
        colour: plan.series.length > 1 ? s.colour : undefined,
        name: s.label,
        value: row[s.key] == null ? 'no figure' : fullNumber(row[s.key], plan.y),
      }))}
    />
  )
}

export function tooltip(plan: Plan, bars = false) {
  return (
    <Tooltip
      content={<PlaceTip plan={plan} />}
      filterNull={false}
      isAnimationActive={false}
      cursor={bars ? { fill: INK, fillOpacity: 0.05 } : { stroke: INK, strokeOpacity: 0.3 }}
    />
  )
}

export function pointTooltip(plan: Plan) {
  return <Tooltip content={<PointTip plan={plan} />} isAnimationActive={false} cursor={{ stroke: INK, strokeOpacity: 0.2 }} />
}

function PointTip({ plan, active, payload }: TooltipProps<number, string> & { plan: Plan }) {
  const row = payload?.[0]?.payload as Plan['data'][number] | undefined
  if (!active || !row) return null
  return (
    <TipBox
      title={row.name ? String(row.name) : undefined}
      rows={[
        { name: columnName(plan.x), value: plan.dated ? plan.labels.full(row.x) : fullNumber(row.x, plan.x) },
        { name: columnName(plan.y), value: fullNumber(row.s0, plan.y) },
      ]}
    />
  )
}
