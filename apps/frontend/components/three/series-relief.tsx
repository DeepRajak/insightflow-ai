"use client"

import { useId, useMemo, useRef } from "react"

import type { SeriesPoint } from "@/lib/api"
import { cn } from "@/lib/utils"
import { engrave } from "./engrave"
import { reliefBlocks, reliefView, reliefWidth, type Values } from "./relief"
import { useScene, type OpenScene } from "./use-scene"

const MOST = 10

/**
 * A series as a row of engraved columns, with the latest change in red. It is an illustration of real
 * data, so it always sits next to the numbers or a flat chart. The drawing is there at once. On a large
 * screen it turns into a 3D scene when the page is quiet (see use-scene.ts).
 * Renders nothing when the series cannot be drawn from zero. A missing value leaves a gap.
 */
export function SeriesRelief({ points, className }: { points: SeriesPoint[]; className?: string }) {
  const host = useRef<HTMLDivElement>(null)
  const id = useId().replace(/\W/g, "")
  const key = JSON.stringify(points.slice(-MOST).map((p) => p.value))

  const { drawing, open } = useMemo(() => {
    const values: Values = JSON.parse(key)
    const known = values.filter((v): v is number => v !== null)
    if (values.length < 4 || known.some((v) => v < 0) || !known.some((v) => v > 0)) return { drawing: null, open: null }
    const wide = reliefWidth(values.length)
    const view = reliefView(values.length, wide / 1000)
    const openScene: OpenScene = async (el, surface, onLost) =>
      (await import("./relief-scene")).openRelief(el, surface, onLost, values)
    return {
      drawing: { box: `${-wide / 2} -500 ${wide} 1000`, lines: engrave(reliefBlocks(values), view, { id, haze: view.haze }) },
      open: openScene,
    }
  }, [key, id])
  const live = useScene(host, open, { minWidth: 1024 })

  return (
    <div className={cn("relative", className)} aria-hidden>
      {drawing && (
        <svg
          viewBox={drawing.box}
          className={cn("absolute inset-0 h-full w-full transition-opacity duration-300", live && "opacity-0")}
          dangerouslySetInnerHTML={{ __html: drawing.lines }}
        />
      )}
      <div ref={host} className={cn("absolute inset-0 transition-opacity duration-300 print:hidden", !live && "opacity-0")} />
    </div>
  )
}
