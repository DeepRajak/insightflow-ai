import type { Metadata } from 'next'

import { HideAChange } from '@/components/accuracy/hide-a-change'
import { Results } from '@/components/accuracy/results'
import { ActionLink } from '@/components/landing/action-link'
import { FooterSection } from '@/components/landing/footer'
import { PageHeader } from '@/components/landing/page-header'

export const metadata: Metadata = {
  title: 'How often is it right?',
  description: 'Measured results, misses included, and a live test: hide a change in a made-up shop and see if InsightFlow finds it.',
  alternates: { canonical: '/accuracy' },
}

export default function AccuracyPage() {
  return (
    <div className="flex min-h-screen flex-col overflow-x-clip bg-background">
      <PageHeader here="/accuracy" />
      <main className="container flex-1 pb-16 pt-10 md:pb-24 md:pt-14">
        <div className="grid items-end gap-x-14 gap-y-5 pb-8 md:pb-10 lg:grid-cols-12">
          <h1 className="heading-display text-[clamp(2.8rem,7vw,6rem)] lg:col-span-7">Hide a change. See if it notices.</h1>
          <p className="max-w-[34rem] text-lg leading-relaxed lg:col-span-5">
            Pick a square of this made-up shop and cut or raise its sales last week. InsightFlow gets the orders, is not
            told what you did, and says what it thinks happened. Further down is the score from doing this hundreds of times.
          </p>
        </div>
        <HideAChange />
        <div className="pt-14 md:pt-20"><Results /></div>
        <section className="mt-16 flex flex-wrap items-center justify-between gap-x-10 gap-y-6 border-t border-ink pt-10 md:mt-24">
          <h2 className="heading-display max-w-[18ch] text-4xl md:text-5xl">Read what it writes when it finds something.</h2>
          <div className="flex flex-wrap gap-3">
            <ActionLink href="/example/chicago">See it on real data</ActionLink>
            <ActionLink href="/register" tone="outline">Try it on your own file</ActionLink>
          </div>
        </section>
      </main>
      <FooterSection />
    </div>
  )
}
