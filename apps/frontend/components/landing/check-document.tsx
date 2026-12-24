"use client"

import { useRef, useState } from "react"
import { Check } from "lucide-react"

import { usePrefersReducedMotion, useScrollProgress } from "@/components/motion"
import { cn } from "@/lib/utils"
import "./story.css"

const STEPS = [
  ["The figures are blanked out", "The AI gets the wording and black bars, so your own figures cannot steer it."],
  ["It writes a query for each blank", "The database runs the query on your data."],
  ["The two are compared", "Fixed code decides if they match. You can open the query behind each one."],
] as const

/** An update someone is about to send. Scrolling blanks its figures, then marks them like a proofreader. */
export function CheckDocumentSection() {
  const track = useRef<HTMLDivElement>(null)
  const draft = useRef<HTMLParagraphElement>(null)
  const reduced = usePrefersReducedMotion()
  const [step, setStep] = useState(0)
  // It starts while the section is still arriving, so most of it is over before the sheet is held.
  useScrollProgress(track, (p) => {
    draft.current?.style.setProperty("--p", p.toFixed(4))
    setStep(p < 0.38 ? 0 : p < 0.62 ? 1 : 2)
  }, { start: [0, 0.4], end: [1, 0.94] })

  return (
    <section id="documents" data-nav="#documents" className="border-t border-ink">
      <div ref={track} className="check-track">
        <div className="check-pin flex items-center pb-8 pt-20 md:py-24">
          <div className="container grid grid-cols-1 items-center gap-x-14 gap-y-6 lg:grid-cols-12">
            <div className="lg:col-span-5">
              <h2 className="heading-display text-[clamp(2.25rem,4.6vw,4.25rem)]">Check the figures before you send it.</h2>
              <ol className="check-steps mt-4 lg:mt-9 lg:space-y-6">
                {STEPS.map(([title, text], i) => {
                  const on = reduced || i === step
                  return (
                    <li key={title} data-on={on} className={cn("flex gap-4 transition-colors duration-300", on ? "text-ink" : "text-ink-mute")}>
                      <span className={cn("tabular grid h-8 w-8 shrink-0 place-items-center border transition-colors duration-300", on ? "border-ink bg-ink text-paper-card" : "border-ink/40")}>
                        {i + 1}
                      </span>
                      <div>
                        <p className="pt-0.5 text-lg font-semibold">{title}</p>
                        <p className="mt-1 max-w-[26rem] leading-relaxed">{text}</p>
                      </div>
                    </li>
                  )
                })}
              </ol>
            </div>

            <div className="min-w-0 lg:col-span-7">
              <div className="border border-ink bg-paper-card p-5 shadow-[8px_8px_0_#0A0A0A] sm:p-6 md:p-12">
                <p className="border-b border-ink/20 pb-4 text-sm text-ink-mute">Draft, weekly update to the board</p>
                <p ref={draft} data-motion className="mt-5 text-lg leading-[2.5] md:mt-6 md:text-2xl md:leading-[2.4]">
                  Revenue in the week of 14 December came to <Figure text="25,268" after="," order={0} /> down{" "}
                  <Figure text="12.6%" order={1} /> on the week before. The West fell to{" "}
                  <Figure text="5,891" after="." order={2} /> Trail Pack accounts for{" "}
                  <Figure text="78%" says="94%" order={3} /> of what the West lost.
                </p>
              </div>
              <p className="mt-5 text-sm text-ink-mute">
                Paste text, or add a PDF, Word or PowerPoint file. This update is made up.
              </p>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}

/** Progress of `--p` through a window, 0 to 1. Without a `--p` it is over, which is the finished state. */
const between = (from: number, to: number) => `clamp(0, (var(--p, 1) - ${from.toFixed(2)}) / ${(to - from).toFixed(2)}, 1)`

/** A figure in the draft. Its mark stands above it, in the space between the lines, so the sentence never moves. */
function Figure({ text, says, after, order }: {
  text: string
  /** What the data says, when that is something else. */
  says?: string
  /** Punctuation that must not start the next line. */
  after?: string
  order: number
}) {
  const hide = 0.14 + order * 0.05
  const show = 0.6 + order * 0.06
  const mark = between(show + 0.03, show + 0.08)
  return (
    <span className="whitespace-nowrap">
      <span className="relative inline-block font-semibold leading-tight">
        {text}
        {says && <span aria-hidden className="absolute inset-x-0 top-1/2 h-0.5 origin-left bg-vermillion" style={{ transform: `scaleX(${mark})` }} />}
        <span
          className={cn("absolute bottom-full left-1/2 leading-none", says ? "text-vermillion-ink" : "text-forest")}
          style={{ opacity: mark, transform: `translateX(-50%) scale(calc(1.6 - 0.6 * ${mark})) rotate(${says ? -4 : 0}deg)` }}
        >
          {says ? <><span className="sr-only">, the data says </span>{says}</> : <Check className="h-4 w-4 md:h-5 md:w-5" strokeWidth={2.5} role="img" aria-label="matches the data" />}
        </span>
        <span
          aria-hidden
          className="absolute inset-0 origin-left bg-ink"
          style={{ transform: `scaleX(calc(${between(hide, hide + 0.08)} * (1 - ${between(show, show + 0.06)})))` }}
        />
      </span>
      {after}
    </span>
  )
}
