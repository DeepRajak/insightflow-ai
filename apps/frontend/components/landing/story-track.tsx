"use client"

import { useCallback, useRef, useState, type CSSProperties, type ReactNode } from "react"
import { useScrollProgress } from "@/components/motion"
import { makeDial } from "@/components/three/math"
import { useScene, type OpenScene } from "@/components/three/use-scene"
import { cn } from "@/lib/utils"
import { CHECKS, STEPS } from "./story-data"

/**
 * The scroll, in screens, against the scene's dial, which counts stages: 0 is the hero, 1 to 5 its shots.
 * The scene arrives at a stage at x.9 and leaves it at x.24, so the pairs are short holds with moves between.
 * Region and product (stages 2 and 3) are one step with two beats.
 */
const AT = [0, 0.6, 0.84, 1.24, 1.44, 1.82, 2.04, 2.46, 2.78, 3.18, 3.4]
const DIAL = [0, 0.9, 1.24, 1.9, 2.24, 2.9, 3.24, 3.9, 4.24, 4.9, 5.4]
const SCREENS = AT[AT.length - 1]
/** Where each step's words take over, and where the last one ends. The ruler fills one column between two of them. */
const EDGES = [0.48, 1.03, 2.24, 2.97, SCREENS]
/** Where a link to a step lands: in the hold, once everything stands still. */
const STOPS = [0.72, 1.34, 2.62, 3.3]

/** Reads `y` off the line through the points (xs, ys). */
function along(x: number, xs: number[], ys: number[]) {
  const i = xs.findIndex((v) => v > x)
  if (i < 0) return ys[ys.length - 1]
  if (i === 0) return ys[0]
  return ys[i - 1] + ((ys[i] - ys[i - 1]) * (x - xs[i - 1])) / (xs[i] - xs[i - 1])
}

export interface Unanswered {
  label: string
  result: string
}

/**
 * The part of the story that follows the scroll. Everything in it is on the page from the start: the hero
 * picture and the drawings of each step. The 3D scene takes their place when the device can carry it.
 */
export function StoryTrack({ children, still, figures, unanswered }: {
  children: ReactNode
  still: ReactNode
  /** For each step, one drawing for each of its stages. */
  figures: ReactNode[][]
  /** A check the sample has too little data for, when there is one. */
  unanswered?: Unanswered | null
}) {
  const track = useRef<HTMLElement>(null)
  const hero = useRef<HTMLDivElement>(null)
  const ruler = useRef<HTMLDivElement>(null)
  const stage = useRef<HTMLDivElement>(null)
  // The scene's stage, 0 on the hero. A step covers one or two of them.
  const [shot, setShot] = useState(0)
  const [position] = useState(() => makeDial())
  const step = STEPS.findIndex((s) => s.stages.includes(shot))

  const open: OpenScene = useCallback(
    async (host, surface, onLost) => {
      const { openInvestigation } = await import("@/components/three/investigation-scene")
      return openInvestigation(host, surface, onLost, position)
    },
    [position],
  )
  const live = useScene(stage, open, { wait: "touch" })

  useScrollProgress(track, (p) => {
    const x = p * SCREENS
    const v = along(x, AT, DIAL)
    position.set(v)
    setShot(x < EDGES[0] ? 0 : Math.min(5, Math.max(1, Math.floor(v + 0.45))))
    if (hero.current) {
      // Gone before the first step's words take its place.
      hero.current.style.opacity = (1 - along(x, [0.18, EDGES[0]], [0, 1])).toFixed(3)
      hero.current.style.transform = `translateY(${(-120 * Math.min(1, x)).toFixed(1)}px)`
    }
    if (ruler.current) ruler.current.style.transform = `scaleX(${along(x, EDGES, [0, 0.25, 0.5, 0.75, 1]).toFixed(4)})`
  }, { start: [0, 0], end: [1, 1], smooth: false })

  return (
    <section
      ref={track}
      data-nav="#notice"
      className="story-track"
      style={{ "--screens": SCREENS } as CSSProperties}
      aria-label="What InsightFlow does, shown on sample data"
    >
      <div className="story-hero">
        <div ref={hero} data-motion className="container pt-[4.75rem] max-md:bg-background md:pt-[15vh]">{children}</div>
      </div>

      {STEPS.map((s, i) => (
        <span
          key={s.id}
          id={s.id}
          className="story-marker absolute"
          style={{ top: `calc((100% - 100svh) * ${(STOPS[i] / SCREENS).toFixed(4)})` }}
        />
      ))}

      <div className="story-pin" data-live={live}>
        <div className="story-still" data-on={shot === 0} aria-hidden="true">{still}</div>
        <div ref={stage} className="story-canvas" aria-hidden="true" />

        <ol className="story-steps">
          {STEPS.map((s, i) => (
            <li key={s.id} data-active={step === i}>
              <div className="story-words container inset-x-0 top-[84px] md:top-[clamp(84px,21vh,230px)]">
                <div className="md:w-[37%] md:max-w-[29rem]">
                  <h2 className="heading-display text-[2rem] md:text-[clamp(2.25rem,3.5vw,3.5rem)]">
                    <span className="sr-only">{`Step ${i + 1}, ${s.name}: `}</span>
                    {s.title}
                  </h2>
                  <div className="mt-3 space-y-2 text-base leading-relaxed md:mt-6 md:space-y-4 md:text-lg">
                    {s.parts.map((text, n) => (
                      <p key={text} className="story-part" data-on={s.parts.length === 1 || shot === s.stages[n]}>{text}</p>
                    ))}
                  </div>
                  {s.id === "challenge" && (
                    <dl className="story-checks mt-3 border-t border-ink text-sm leading-snug md:mt-6 md:text-base">
                      {[...CHECKS, ...(unanswered ? [unanswered] : [])].map((c) => (
                        <div key={c.label} className="flex flex-wrap justify-between gap-x-3 border-b border-ink/25 py-1.5 md:block md:py-2.5">
                          <dt className="font-medium">{c.label}</dt>
                          <dd className="text-ink-mute">{c.result}</dd>
                        </div>
                      ))}
                    </dl>
                  )}
                </div>
              </div>
              <div className="story-drawing">
                {s.stages.map((n, k) => (
                  <div key={n} className="story-view" data-on={shot === n}>{figures[i][k]}</div>
                ))}
              </div>
            </li>
          ))}
        </ol>

        <nav aria-label="Investigation steps" className="story-ruler absolute inset-x-0 bottom-0 bg-background" data-on={shot > 0}>
          <div className="container">
            <div className="relative h-px bg-ink/25">
              <div ref={ruler} className="absolute inset-x-0 -top-px h-[3px] origin-left scale-x-0 bg-ink" />
            </div>
            <ol className="grid grid-cols-4">
              {STEPS.map((s, i) => (
                <li key={s.id}>
                  <a
                    href={`#${s.id}`}
                    aria-current={step === i ? "step" : undefined}
                    className={cn(
                      "flex min-h-14 items-center gap-2.5 text-sm transition-colors hover:text-ink focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ink md:text-base",
                      step === i ? "font-medium text-ink" : "text-ink-mute",
                    )}
                  >
                    <span className="tabular hidden md:inline">{i + 1}</span>
                    {s.name}
                  </a>
                </li>
              ))}
            </ol>
          </div>
        </nav>
        <p className="story-note" data-on={shot > 0}>
          Sample data<span className={shot > 0 ? "hidden" : "hidden sm:inline"}>: 32 weeks of revenue in a made-up shop, one column per week</span>
        </p>
      </div>
    </section>
  )
}
