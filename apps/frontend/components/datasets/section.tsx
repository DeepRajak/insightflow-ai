'use client'

import { ChevronDown } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'

export function Section({ id, title, note, children }: { id: string; title: string; note?: ReactNode; children: ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className="scroll-mt-24">
      <header className="mb-5 flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <h2 id={`${id}-title`} className="heading-display text-3xl">{title}</h2>
        {note && <div className="text-sm text-ink-mute">{note}</div>}
      </header>
      {children}
    </section>
  )
}

/** One part of a section, closed until someone wants it. `now` says what it holds while it is closed. */
export function Part({ id, title, now, open, children }: {
  id: string; title: string; now: ReactNode
  /** Open from the start, because something in it needs a person. */
  open?: boolean
  children: ReactNode
}) {
  // Read once, or mending the last thing in it would close it under the reader's hands.
  const [first] = useState(open)
  return (
    <details id={id} open={first} className="group/part scroll-mt-24 border-b border-ink/20">
      <summary className="grid cursor-pointer list-none grid-cols-[minmax(0,1fr)_auto] items-baseline gap-x-6 gap-y-1 py-4 focus-visible:outline focus-visible:outline-2 focus-visible:outline-ink md:grid-cols-[15rem_minmax(0,1fr)_auto] [&::-webkit-details-marker]:hidden">
        <h3 className="font-semibold underline-offset-4 [summary:hover_&]:underline">{title}</h3>
        <span className="col-span-2 row-start-2 min-w-0 break-words text-ink-mute md:col-span-1 md:row-start-auto">{now}</span>
        <ChevronDown className="col-start-2 row-start-1 h-5 w-5 self-center transition-transform group-open/part:rotate-180 motion-reduce:transition-none md:col-start-3" aria-hidden />
      </summary>
      <div className="pb-8 pt-3">{children}</div>
    </details>
  )
}

/** Goes to a part of the page by its id, and opens it when it is closed. */
export function reveal(id: string) {
  const part = document.getElementById(id)
  if (!part) return
  if (part instanceof HTMLDetailsElement) part.open = true
  part.scrollIntoView()
}

/** What a setting means on the left, the setting itself on the right. */
export function Explained({ about, children }: { about: ReactNode; children: ReactNode }) {
  return (
    <div className="grid gap-x-12 gap-y-6 lg:grid-cols-12">
      <div className="space-y-3 leading-relaxed text-ink-mute lg:col-span-4">{about}</div>
      <div className="min-w-0 lg:col-span-8">{children}</div>
    </div>
  )
}

/**
 * Mounts `children` once they are about to come on screen, so their request and script wait
 * until someone is likely to read them. `waiting` has to be as tall as they will be.
 */
export function Near({ waiting, className, children }: { waiting: ReactNode; className?: string; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)
  const [near, setNear] = useState(false)
  useEffect(() => {
    if (near || !ref.current) return
    const io = new IntersectionObserver(([e]) => e.isIntersecting && setNear(true), { rootMargin: '600px 0px' })
    io.observe(ref.current)
    return () => io.disconnect()
  }, [near])
  return <div ref={ref} className={className}>{near ? children : waiting}</div>
}

/** For a part of the page that did not load. The rest of the page still works. */
export function PartError({ what, onRetry }: { what: string; onRetry: () => void }) {
  return (
    <p role="alert" className="leading-relaxed">
      Could not load {what}. The server may be waking up.{' '}
      <button type="button" onClick={onRetry} className="link min-h-10 font-medium">Try again</button>
    </p>
  )
}
