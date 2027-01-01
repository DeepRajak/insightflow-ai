import type { CSSProperties } from "react"
import Link from "next/link"
import { bigChanges } from "@/components/accuracy/summary"
import { OpenDemo } from "@/components/shared/open-demo"
import { HERO_LABEL } from "@/components/three/choreography"
import results from "@/lib/accuracy.json"
import { ActionLink, actionLink } from "./action-link"
import { UNANSWERED } from "./example-facts"
import { heroLabelSpot, type Frame } from "./hero-still"
import { STEPS } from "./story-data"
import { StoryFigure } from "./story-figure"
import { StoryTrack } from "./story-track"
import "./story.css"

/** Hero and investigation in one. The scene stays put while the reader scrolls the story past it. */
export function Investigation() {
  const big = bigChanges()
  const { quiet } = results.engine
  return (
    <StoryTrack
      still={<HeroStill />}
      figures={STEPS.map((s) => s.stages.map((n) => <StoryFigure key={n} step={n} className="h-full w-full" />))}
      unanswered={UNANSWERED}
    >
      <h1 className="heading-display max-w-[11ch] text-[clamp(2.9rem,7.6vw,7.25rem)] [text-wrap:initial] md:max-w-none">
        The analyst that <br className="hidden md:block" />
        shows its receipts.
      </h1>
      <p className="mt-3 max-w-[29rem] text-base leading-relaxed md:mt-7 md:text-lg">
        Upload a spreadsheet of sales, orders or costs. InsightFlow finds the week or month that moved, shows which
        product or region it sits in, and runs checks that could prove it wrong.
        {/* A phone has no room for it above the picture. */}
        <span className="hidden md:inline"> The demo is a made-up shop, and it needs no account.</span>
      </p>
      <div className="mt-4 flex max-w-[29rem] flex-wrap items-center gap-x-6 gap-y-0.5 sm:gap-3 md:mt-7 xl:max-w-[37rem]">
        <OpenDemo className={actionLink("ink", "disabled:cursor-default")} noteClassName="mt-2" />
        <ActionLink
          href="/example"
          tone="outline"
          className="max-sm:min-h-10 max-sm:border-0 max-sm:bg-transparent max-sm:px-0 max-sm:py-2 max-sm:underline max-sm:decoration-ink/40 max-sm:underline-offset-[6px]"
        >
          Read an example
        </ActionLink>
        <Link
          href="/accuracy"
          className="inline-block py-2 font-medium underline decoration-ink/40 underline-offset-[6px] hover:decoration-ink focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink sm:ml-2"
        >
          Test its accuracy
        </Link>
      </div>
      <p className="tabular mt-1.5 max-w-[29rem] text-sm text-ink-mute md:mt-6 md:text-base">
        On made-up shops it named <strong className="font-semibold text-ink">{big.found} of {big.tried}</strong> large hidden
        changes and raised a false alarm in <strong className="font-semibold text-ink">{quiet.false_alarm} of {quiet.tried}</strong> quiet
        ones.
      </p>
    </StoryTrack>
  )
}

/** The first frame of the 3D scene as a picture. Drawn at build time, on screen with the first paint. */
function HeroStill() {
  return (
    <>
      <picture>
        <source media="(max-width: 767px)" srcSet="/hero-tall.svg" />
        <img src="/hero-wide.svg" alt="" fetchPriority="high" className="h-full w-full" />
      </picture>
      {(["wide", "tall"] as const).map((frame: Frame) => {
        const [x, y] = heroLabelSpot(frame)
        return (
          <p
            key={frame}
            className="story-label story-still-label"
            data-frame={frame}
            data-on
            data-red
            style={{ "--x": Math.round(x) / 1000, "--y": Math.round(y) / 1000 } as CSSProperties}
          >
            <b>{HERO_LABEL.text}</b>
            <span>{HERO_LABEL.sub}</span>
          </p>
        )
      })}
    </>
  )
}
