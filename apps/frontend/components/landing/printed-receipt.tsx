"use client"

import { useRef } from "react"
import { useScrollProgress } from "@/components/motion"

const LINES = ["What changed", "Where it sits", "Checks passed", "Query"]
const TEETH = Array.from({ length: 26 }, (_, i) => `${(i * 4).toFixed(0)}% ${i % 2 ? 0 : 10}px`).join(", ")
const LEFT = "(1 - var(--p, 1))"

/** A receipt with nothing on it yet. Scrolling feeds it up out of the slot at the foot of the section. */
export function PrintedReceipt() {
  const ref = useRef<HTMLDivElement>(null)
  useScrollProgress(ref, (p) => ref.current?.style.setProperty("--p", p.toFixed(4)), { start: [0, 0.9], end: [1, 1] })

  return (
    <div ref={ref} data-motion aria-hidden="true" className="relative mx-auto h-[18.5rem] w-[16rem] self-end overflow-clip [perspective:900px] md:col-span-5 md:h-[28rem] md:w-[21rem]">
      <div
        className="h-full origin-bottom bg-paper-card px-6 pt-7 text-ink md:px-7 md:pt-10"
        style={{
          clipPath: `polygon(${TEETH}, 100% 100%, 0 100%)`,
          transform: `translateY(calc(${LEFT} * 96%)) rotateX(calc(${LEFT} * -34deg))`,
        }}
      >
        <p className="heading-display text-3xl md:text-4xl">InsightFlow</p>
        <div className="mt-4 border-t-[3px] border-ink" />
        {LINES.map((r) => (
          <div key={r} className="flex items-end gap-3 pt-3 md:pt-5">
            {r}
            <span className="mb-1.5 flex-1 border-b border-dashed border-ink/50" />
          </div>
        ))}
        <div className="mt-4 border-t border-ink md:mt-7" />
        <p className="mt-3 md:mt-4">Waiting for your data</p>
      </div>
      <div className="absolute inset-x-0 bottom-0 h-2 bg-ink" />
    </div>
  )
}
