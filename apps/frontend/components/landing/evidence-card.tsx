"use client"

import { useCallback, useEffect, useRef, useState, type RefObject } from "react"
import { Lift, Parallax, useScrollProgress } from "@/components/motion"
import { cn } from "@/lib/utils"
import type { FACTS, FigureKey, Source } from "./example-facts"
import "./story.css"

/** The order the scroll reads them in. */
const ORDER: FigureKey[] = ["total", "region", "product"]

/** A write-up whose figures open the query behind them, and the thread between the two. */
export function EvidenceCard({ facts, sources }: { facts: typeof FACTS; sources: Record<FigureKey, Source> }) {
  const [open, setOpen] = useState<FigureKey>("total")
  const card = useRef<HTMLDivElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const pressed = useRef(false)

  // On a wide screen the figures open one after the other as the sheet goes by, until the reader presses one.
  useScrollProgress(card, (p) => {
    if (pressed.current || !window.matchMedia("(min-width: 1024px)").matches) return
    setOpen(ORDER[Math.min(ORDER.length - 1, Math.floor(p * ORDER.length))])
  }, { start: [0, 0.5], end: [0.62, 0.5], smooth: false })

  // The sheet settles while the section arrives, so the thread follows until it lies flat.
  const redraw = useRef<() => void>(() => {})
  useScrollProgress(card, () => redraw.current())

  const show = (key: FigureKey) => {
    pressed.current = true
    setOpen(key)
    // On a phone the query sits under the article, so bring it into view.
    const box = panel.current?.getBoundingClientRect()
    if (!box || box.top < window.innerHeight * 0.6) return
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches
    window.scrollBy({ top: box.top - window.innerHeight * 0.4, behavior: calm ? "auto" : "smooth" })
  }

  const figure = (key: FigureKey, text: string) => (
    <button
      type="button"
      onClick={() => show(key)}
      aria-pressed={open === key}
      data-figure={key}
      aria-controls="evidence-source"
      className={cn(
        "tabular -mx-0.5 px-0.5 font-medium underline decoration-[1.5px] underline-offset-[5px] transition-colors duration-150",
        "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink",
        open === key ? "bg-ink text-paper decoration-transparent" : "decoration-vermillion hover:bg-ink/10",
      )}
    >
      {text}
    </button>
  )

  return (
    <div ref={card} className="relative mt-8 grid grid-cols-1 items-start gap-y-6 md:mt-12 lg:grid-cols-12">
      <Thread open={open} panel={panel} redraw={redraw} />
      {/* Two blank sheets lying further down the pile. */}
      <Parallax offset={-70} rotate={5} className="pointer-events-none !absolute left-[6%] top-0 hidden h-[26rem] w-[46%] lg:block">
        <div className="h-full border border-ink/30 bg-paper" />
      </Parallax>
      <Parallax offset={-30} rotate={-7} className="pointer-events-none !absolute -left-4 top-10 hidden h-[26rem] w-[50%] lg:block">
        <div className="h-full border border-ink/40 bg-paper" />
      </Parallax>

      <Lift angle={24} turn={-3} className="z-10 min-w-0 lg:col-span-8 lg:col-start-1 lg:row-start-1">
        <article className="border border-ink bg-paper-card p-6 shadow-[8px_8px_0_#0A0A0A] md:p-10 lg:pr-[calc(25%+3rem)]">
          <p className="text-sm text-ink-mute">From an investigation of a made-up shop</p>
          <h3 className="heading-display mt-3 text-3xl md:text-4xl">Trail Pack in West fell by more than the total</h3>
          <div className="mt-5 space-y-4 text-lg leading-relaxed xl:text-xl xl:leading-relaxed">
            <p>
              Revenue was {figure("total", facts.after)} in the week of 14 December, down {figure("total", facts.fall)} from{" "}
              {facts.before} the week before.
            </p>
            <p>
              West lost {figure("region", facts.west)}, more than the whole drop, because South gained{" "}
              {figure("region", facts.south)}. North and East barely moved.
            </p>
            <p>
              Inside West, Trail Pack is down {figure("product", facts.pack)}. That is {figure("product", facts.share)} of what
              West lost. The data shows where the change sits. It does not show the reason.
            </p>
          </div>
        </article>
      </Lift>

      {/* On a wide screen all three lie in one place, so the tallest sets the height and nothing below moves. */}
      <div
        ref={panel}
        id="evidence-source"
        aria-live="polite"
        className="z-30 grid min-w-0 grid-cols-1 border border-ink bg-ink text-paper lg:col-span-6 lg:col-start-7 lg:row-start-1 lg:mt-14"
      >
        {ORDER.map((key) => (
          <Panel key={key} source={sources[key]} on={open === key} />
        ))}
      </div>
    </div>
  )
}

function Panel({ source, on }: { source: Source; on: boolean }) {
  const cell = "px-5 md:px-6"
  return (
    <div className={cn("min-w-0 flex-col lg:[grid-area:1/1]", on ? "flex" : "hidden lg:invisible lg:flex")}>
      <p className={cn("border-b border-paper/30 py-3 text-base font-medium", cell)}>{source.name}</p>
      <pre
        className={cn("overflow-x-auto py-4 font-mono text-[0.8125rem] leading-[1.5] focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-4 focus-visible:outline-paper", cell)}
        tabIndex={0}
        aria-label="SQL query"
      >
        {source.sql}
      </pre>
      <div className="overflow-x-auto border-t border-paper/30 py-3">
        <table className="tabular w-full text-sm md:text-base">
          <thead>
            <tr>
              {source.head.map((h, i) => (
                <th key={h} scope="col" className={cn("pb-1 text-sm font-normal text-paper/70", cell, i || source.head.length === 2 ? "text-right" : "text-left")}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {source.rows.map((r) => (
              <tr key={r[0]}>
                {r.map((c, i) => (
                  <td key={i} className={cn("py-0.5", cell, i || r.length === 2 ? "text-right" : "text-left")}>{c}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className={cn("tabular mt-auto border-t border-paper/30 py-3 font-medium", cell)}>{source.sum}</p>
    </div>
  )
}

/**
 * The red thread from the sentence being read to the query it came from. It brackets the
 * paragraph in the margin, so it never runs across the words. Wide screens only.
 */
function Thread({ open, panel, redraw }: {
  open: FigureKey
  panel: RefObject<HTMLDivElement | null>
  redraw: RefObject<() => void>
}) {
  const svg = useRef<SVGSVGElement>(null)
  const [path, setPath] = useState("")

  const measure = useCallback(() => {
    const box = svg.current?.getBoundingClientRect()
    if (!box?.width) return setPath("")
    const from = svg.current?.parentElement?.querySelector(`[data-figure="${open}"]`)?.closest("p")?.getBoundingClientRect()
    const to = panel.current?.getBoundingClientRect()
    if (!from || !to) return setPath("")
    const px = (n: number) => n.toFixed(1)
    const end = to.left - box.left
    const margin = Math.min(from.right - box.left + 8, end - 12)
    const middle = (from.top + from.bottom) / 2 - box.top
    const bracket = `M${px(margin)} ${px(from.top - box.top + 4)} V${px(from.bottom - box.top - 4)}`
    // Straight across when the query is level with the sentence, otherwise down to its title.
    const title = to.top - box.top + 26
    const across = middle >= title ? `H${px(end)}` : `H${px((margin + end) / 2)} V${px(title)} H${px(end)}`
    setPath(`${bracket} M${px(margin)} ${px(middle)} ${across}`)
  }, [open, panel])

  useEffect(() => {
    redraw.current = measure
    measure()
    const sizes = new ResizeObserver(measure)
    if (svg.current) sizes.observe(svg.current)
    return () => sizes.disconnect()
  }, [measure, redraw])

  return (
    <svg ref={svg} aria-hidden className="pointer-events-none absolute inset-0 z-20 hidden h-full w-full overflow-visible lg:block">
      {path && <path key={open} d={path} pathLength={1} className="evidence-thread" fill="none" stroke="#D2391E" strokeWidth={2.5} />}
    </svg>
  )
}
