'use client'

import dynamic from 'next/dynamic'
import { useEffect, useRef, useState } from 'react'

import type { SeriesPoint } from '@/lib/api'
import { cn } from '@/lib/utils'

const Relief = dynamic(() => import('./relief'), { ssr: false })
const MOST = 10

/** Columns are drawn from zero, so a series that goes below it, or is very short, has no figure. */
export function hasFigure(points: SeriesPoint[] = []) {
  const values = points.slice(-MOST).map((p) => p.value ?? 0)
  return values.length >= 4 && values.every((v) => v >= 0) && values.some((v) => v > 0)
}

/** What the red in the figure is, for its caption. */
export const redIs = (grain = 'period') => `Red is the difference from the ${grain} before.`

/**
 * The last ten periods as columns. Red is the difference between the last two, as in relief.ts. The flat drawing is there from the first
 * paint. On a wide screen the 3D one takes its place, once the browser is idle and it is in view.
 */
export function SeriesFigure({
  points,
  caption,
  className,
}: {
  points: SeriesPoint[]
  caption?: string
  className?: string
}) {
  const box = useRef<HTMLDivElement>(null)
  const [deep, setDeep] = useState(false)

  useEffect(() => {
    const roomy = matchMedia('(min-width: 1024px) and (prefers-reduced-motion: no-preference)').matches
    if (!roomy || !('WebGL2RenderingContext' in window) || !box.current) return
    let cancel = () => {}
    // The flat drawing goes once the 3D one is here. If that does not load, the flat one simply stays.
    const load = () => void import('./relief').then(() => setDeep(true), () => {})
    const seen = new IntersectionObserver(([e]) => {
      if (!e.isIntersecting) return
      seen.disconnect()
      if ('requestIdleCallback' in window) {
        const id = window.requestIdleCallback(load, { timeout: 4000 })
        cancel = () => window.cancelIdleCallback(id)
      } else {
        const id = setTimeout(load, 1500)
        cancel = () => clearTimeout(id)
      }
    })
    seen.observe(box.current)
    return () => {
      seen.disconnect()
      cancel()
    }
  }, [])

  if (!hasFigure(points)) return null
  const values = points.slice(-MOST).map((p) => p.value ?? 0)
  const top = Math.max(...values)
  const last = values.length - 1
  // The red piece runs from the lower of the last two values to the higher one.
  const [low, high] = [values[last - 1], values[last]].sort((a, b) => a - b)
  return (
    <figure className={className}>
      <div ref={box} className="relative h-40 lg:h-80" aria-hidden>
        <div className={cn('flex h-full items-end gap-1.5 border-b border-ink transition-opacity delay-300 duration-500 sm:gap-2', deep && 'opacity-0')}>
          {values.map((v, i) => (
            <span key={i} className="flex flex-1 flex-col bg-ink/75" style={{ height: `${((i === last ? high : v) / top) * 100}%` }}>
              {i === last && high > low && <span className="bg-vermillion" style={{ height: `${((high - low) / high) * 100}%` }} />}
            </span>
          ))}
        </div>
        {deep && <Relief points={points} />}
      </div>
      {caption && <figcaption className="mt-3 text-sm text-ink-mute">{caption}</figcaption>}
    </figure>
  )
}
