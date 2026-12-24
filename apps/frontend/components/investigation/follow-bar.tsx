'use client'

import { useEffect, useRef, useState, type RefObject } from 'react'

import type { Verdict } from '@/lib/api'
import { cn } from '@/lib/utils'
import { VerdictStamp } from './verdict'

export interface FollowSection {
  id: string
  label: string
}

/**
 * Follows the reader down a long investigation: the finding, where they are in it, and how far
 * is left. Appears once the headline has scrolled away and sits right under the app header.
 */
export function FollowBar({
  title, verdict, sections, article,
}: {
  title: string
  verdict: Verdict
  sections: FollowSection[]
  article: RefObject<HTMLElement | null>
}) {
  const [on, setOn] = useState(false)
  const [here, setHere] = useState<string>()
  const nav = useRef<HTMLElement>(null)
  const read = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const update = () => {
      const line = window.innerHeight * 0.4
      const passed = sections.filter((s) => {
        const el = document.getElementById(s.id)
        return el && el.getBoundingClientRect().top <= line
      })
      setHere(passed.at(-1)?.id)
      const header = article.current?.querySelector('header')
      setOn(!!header && header.getBoundingClientRect().bottom < 64)
      const box = article.current?.getBoundingClientRect()
      if (!box || !read.current) return
      const share = -box.top / Math.max(1, box.height - window.innerHeight)
      read.current.style.transform = `scaleX(${Math.min(1, Math.max(0, share))})`
    }
    update()
    window.addEventListener('scroll', update, { passive: true })
    window.addEventListener('resize', update)
    return () => {
      window.removeEventListener('scroll', update)
      window.removeEventListener('resize', update)
    }
  }, [sections, article])

  // On a phone the names do not all fit, so the bar slides along to keep the current one in view.
  useEffect(() => {
    const bar = nav.current
    const link = bar?.querySelector<HTMLElement>('[aria-current]')
    if (bar && link) bar.scrollLeft = link.offsetLeft - bar.offsetLeft - (bar.clientWidth - link.offsetWidth) / 2
  }, [here])

  return (
    <div
      data-on={on}
      className="invisible fixed inset-x-0 top-[66px] z-20 -translate-y-full border-b border-ink bg-background transition-[transform,visibility] duration-200 data-[on=true]:visible data-[on=true]:translate-y-0 motion-reduce:transition-none"
    >
      <div className="container flex h-12 items-center gap-6">
        <p className="heading-display hidden min-w-0 flex-1 truncate text-lg lg:block">{title}</p>
        <nav ref={nav} aria-label="Parts of this investigation" className="flex min-w-0 gap-5 overflow-x-auto text-sm [scrollbar-width:none]">
          {sections.map((s) => (
            <a
              key={s.id}
              href={`#${s.id}`}
              aria-current={here === s.id ? 'true' : undefined}
              className={cn(
                'whitespace-nowrap py-3 focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ink',
                here === s.id ? 'font-semibold text-ink' : 'text-ink-mute hover:text-ink',
              )}
            >
              {s.label}
            </a>
          ))}
        </nav>
        <span className="hidden sm:block"><VerdictStamp verdict={verdict} /></span>
      </div>
      <div ref={read} aria-hidden className="absolute inset-x-0 -bottom-px h-0.5 origin-left scale-x-0 bg-ink" />
    </div>
  )
}
