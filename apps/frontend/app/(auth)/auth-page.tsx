'use client'

import Link from 'next/link'
import { useEffect, useRef, useSyncExternalStore } from 'react'

import { StoryFigure } from '@/components/landing/story-figure'
import { Tilt } from '@/components/motion'
import { action } from '@/components/shared/action'
import { OpenDemo } from '@/components/shared/open-demo'
import { cn } from '@/lib/utils'

const noop = () => () => {}
const readNext = () => {
  const next = new URLSearchParams(window.location.search).get('next')
  return next ? `?next=${encodeURIComponent(next)}` : ''
}

/** The `?next=` of this page, to hand on to the other sign-in pages. An invitation must survive the detour. */
export function useNext(): string {
  return useSyncExternalStore(noop, readNext, () => '')
}

/** Whether someone was sent here because their demo is over. */
export function useDemoEnded(): boolean {
  return useSyncExternalStore(noop, () => new URLSearchParams(window.location.search).get('demo') === 'ended', () => false)
}

const FOCUS = 'focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ink'

export function TextLink({ href, className, children }: { href: string; className?: string; children: React.ReactNode }) {
  return (
    <Link href={href} className={cn('link hover:text-vermillion-ink', FOCUS, className)}>
      {children}
    </Link>
  )
}

/** The frame of every sign-in page: the form, with a picture beside it when there is room. */
export function AuthPage({
  title,
  intro,
  corner,
  figure,
  takeFocus = false,
  children,
}: {
  title: string
  intro: React.ReactNode
  /** The way to the other form, top right. */
  corner?: { href: string; label: string }
  figure: { step: number; headline: string; caption: string }
  /** For a page that takes the place of a form. The keyboard and the screen reader go to its title. */
  takeFocus?: boolean
  children: React.ReactNode
}) {
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    if (takeFocus) heading.current?.focus()
  }, [takeFocus])

  return (
    <div className="flex min-h-dvh flex-col bg-background text-foreground">
      <header className="border-b border-ink">
        <div className="container flex h-16 items-center justify-between gap-6">
          <Link href="/" className={cn('heading-display inline-flex min-h-10 items-center text-2xl', FOCUS)}>InsightFlow</Link>
          {corner && <TextLink href={corner.href} className="py-2">{corner.label}</TextLink>}
        </div>
      </header>

      <main className="flex flex-1 items-stretch">
        <aside className="hidden w-1/2 overflow-clip border-r border-ink bg-paper-soft p-12 lg:flex lg:flex-col lg:justify-center lg:gap-10">
          <p className="heading-display max-w-[16ch] text-4xl xl:text-5xl">{figure.headline}</p>
          <Tilt max={4}>
            <figure>
              <StoryFigure step={figure.step} className="mx-auto max-h-[46vh] w-full" />
              <figcaption className="mt-4 text-sm text-ink-mute">{figure.caption}</figcaption>
            </figure>
          </Tilt>
        </aside>

        <div className="flex w-full justify-center px-6 py-10 sm:py-16 lg:w-1/2 lg:items-center">
          <div className="w-full max-w-sm">
            <h1 ref={heading} tabIndex={takeFocus ? -1 : undefined} className="heading-display text-5xl focus:outline-none sm:text-6xl">{title}</h1>
            <p className="mt-3 leading-relaxed text-ink-mute">{intro}</p>
            {children}
            <div className="mt-8 border-t border-ink/20 pt-6">
              <p className="leading-relaxed text-ink-mute">
                Just looking? The demo is a made-up shop, and it needs no account. You can also{' '}
                <TextLink href="/example" className="text-ink">read an example</TextLink>.
              </p>
              <OpenDemo className={action('secondary', 'mt-4 min-h-12 w-full text-base')} noteClassName="mt-3" />
            </div>
          </div>
        </div>
      </main>
    </div>
  )
}
