"use client"

import { useRef } from "react"
import { motion } from "framer-motion"
import { AnimatedBeam } from "@/components/animated/animated-beam"
import { cn } from "@/lib/utils"

const NODE_CLS =
  "grid place-items-center border border-foreground bg-background h-14 w-14 font-mono text-[10px] uppercase tracking-[0.15em]"

const Node = ({
  innerRef,
  label,
  primary,
}: {
  innerRef: React.RefObject<HTMLDivElement | null>
  label: string
  primary?: boolean
}) => (
  <div className="flex flex-col items-center gap-2">
    <div
      ref={innerRef}
      className={cn(
        NODE_CLS,
        primary && "border-vermillion bg-vermillion text-paper",
      )}
    >
      {label.slice(0, 3)}
    </div>
    <span className="font-mono text-[10px] uppercase tracking-[0.15em] text-foreground/60">
      {label}
    </span>
  </div>
)

export function AIFlowSection() {
  const containerRef = useRef<HTMLDivElement>(null)
  const csvRef = useRef<HTMLDivElement>(null)
  const dbRef = useRef<HTMLDivElement>(null)
  const apiRef = useRef<HTMLDivElement>(null)
  const aiRef = useRef<HTMLDivElement>(null)
  const chartRef = useRef<HTMLDivElement>(null)

  return (
    <section className="relative border-t border-foreground/15 py-24 sm:py-32">
      <div className="container">
        <div className="mb-16 grid items-baseline gap-4 md:grid-cols-12">
          <span className="eyebrow md:col-span-2">Diagram 01</span>
          <h2 className="font-serif text-4xl font-light leading-[1.05] tracking-tighter sm:text-5xl md:col-span-10">
            Data goes in.{" "}
            <span className="italic text-vermillion">Decisions come out.</span>
          </h2>
        </div>

        <motion.div
          ref={containerRef}
          initial={{ opacity: 0 }}
          whileInView={{ opacity: 1 }}
          viewport={{ once: true }}
          transition={{ duration: 0.7 }}
          className="relative mx-auto flex h-[320px] max-w-4xl items-center justify-between border border-foreground bg-paper-card p-10"
        >
          <div className="flex flex-col gap-10">
            <Node innerRef={csvRef} label="CSV" />
            <Node innerRef={dbRef} label="DB" />
            <Node innerRef={apiRef} label="API" />
          </div>

          <Node innerRef={aiRef} label="AI Core" primary />
          <Node innerRef={chartRef} label="Chart" primary />

          <AnimatedBeam
            containerRef={containerRef}
            fromRef={csvRef}
            toRef={aiRef}
            curvature={-30}
            pathColor="hsl(var(--foreground))"
            pathOpacity={0.25}
            gradientStartColor="hsl(11 75% 47%)"
            gradientStopColor="hsl(0 0% 4%)"
          />
          <AnimatedBeam
            containerRef={containerRef}
            fromRef={dbRef}
            toRef={aiRef}
            pathColor="hsl(var(--foreground))"
            pathOpacity={0.25}
            gradientStartColor="hsl(11 75% 47%)"
            gradientStopColor="hsl(0 0% 4%)"
            delay={0.4}
          />
          <AnimatedBeam
            containerRef={containerRef}
            fromRef={apiRef}
            toRef={aiRef}
            curvature={30}
            pathColor="hsl(var(--foreground))"
            pathOpacity={0.25}
            gradientStartColor="hsl(11 75% 47%)"
            gradientStopColor="hsl(0 0% 4%)"
            delay={0.8}
          />
          <AnimatedBeam
            containerRef={containerRef}
            fromRef={aiRef}
            toRef={chartRef}
            pathColor="hsl(var(--foreground))"
            pathOpacity={0.25}
            gradientStartColor="hsl(11 75% 47%)"
            gradientStopColor="hsl(0 0% 4%)"
            delay={1.2}
          />
        </motion.div>

        <p className="mt-6 text-center font-mono text-[10px] uppercase tracking-[0.18em] text-muted-foreground">
          Each beam is a typed contract — JSON-Schema in, JSON-Schema out.
        </p>
      </div>
    </section>
  )
}
