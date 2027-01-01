'use client'

import { Check, CircleHelp, Info, TriangleAlert } from 'lucide-react'
import dynamic from 'next/dynamic'
import { useMemo, useRef, useState, type ReactNode } from 'react'

import { SeriesFigure, hasFigure } from '@/components/brief/series-figure'
import { ContributionChart } from '@/components/investigation/contribution-chart'
import { EvidenceList } from '@/components/investigation/evidence-list'
import { OtherWays } from '@/components/investigation/other-ways'
import { stampRecord, VERDICT, VerdictStamp } from '@/components/investigation/verdict'
import { otherWays, type Ways } from '@/components/investigation/ways'
import { usePrefersReducedMotion } from '@/components/motion/use-prefers-reduced-motion'
import { action } from '@/components/shared/action'
import type { CheckStatus, EvidenceItem, InvestigationResult } from '@/lib/api'
import { cn, formatChange, formatMeasure } from '@/lib/utils'

// Both follow the scroll, and nothing above the fold needs them.
const FollowBar = dynamic(() => import('./follow-bar').then((m) => m.FollowBar), { ssr: false })
const SeriesChart = dynamic(() => import('./series-chart').then((m) => m.SeriesChart), {
  loading: () => <div className="h-[288px]" aria-hidden />,
})

/** The closing sentence of a write-up counts the checks. On this page the section on checks shows them. */
const TOLD_BELOW = /^(\d+ checks? tried to overturn this finding and none did|\w+ checks? could have lowered its grade\. (None did|It did not))\.$/

/** A finished investigation. The same page inside the app, behind a shared link and as the public example. */
export function WriteUp({ result, byline, actions, ending, receipts, datasetId, children }: {
  result: InvestigationResult
  byline: ReactNode
  /** Buttons for the whole page. Beside the byline, and on a phone below the verdict, so the finding comes first. */
  actions?: ReactNode
  /** What it turned out to be. Only inside the app: it can name people. */
  ending?: ReactNode
  /** What to say above the queries. */
  receipts: ReactNode
  /** Set for someone who can open the dataset, to offer running each query again. */
  datasetId?: string
  children: ReactNode
}) {
  const { scope, headline, story } = result
  const [open, setOpen] = useState<Set<string>>(new Set())
  const [split, setSplit] = useState(0)
  const reduced = usePrefersReducedMotion()
  const article = useRef<HTMLElement>(null)
  const fmt = (v: number | null, signed = false) => formatMeasure(v, scope.format, scope.currency, { signed })

  const record = stampRecord(result.verdict)
  const { alternatives } = result
  const found = useMemo(() => (alternatives ? otherWays(alternatives) : null), [alternatives])
  // With one other way left there is little to compare, so the check is left out, as the server does.
  const ways = found && found.others.length > 1 ? found : null
  const checks = result.checks.filter((c) => c.id !== CHOICES || !alternatives || ways)
  const listed = checks.filter((c) => c.id !== CHOICES || !ways)
  const choice = ways && checks.find((c) => c.id === CHOICES)
  const evidence = useMemo(() => receiptsOf(result, found), [result, found])

  function toggle(id: string, on: boolean) {
    setOpen((was) => {
      if (was.has(id) === on) return was
      const next = new Set(was)
      if (on) next.add(id)
      else next.delete(id)
      return next
    })
  }
  function show(id: string) {
    toggle(id, true)
    const el = document.getElementById(`evidence-${id}`)
    el?.scrollIntoView({ behavior: reduced ? 'auto' : 'smooth', block: 'start' })
    el?.querySelector('summary')?.focus({ preventScroll: true })
  }

  const driver = result.drivers[split]
  const followed = new Map(result.path.map((p) => [p.dimension, String(p.segment)]))
  const passed = checks.filter((c) => c.status === 'pass').length
  const recent = upTo(result)
  const hasSeries = result.series.filter((p) => p.value != null).length > 1
  const hasDrivers = result.drivers.length > 0
  const hasNext = story.next_steps.length > 0
  const paragraphs = story.paragraphs.filter((p) => !TOLD_BELOW.test(p.text))
  // A shared link can leave the SQL out. The buttons then lead to results only.
  const behind = evidence.some((e) => e.sql) ? 'query' : 'result'
  const sections = useMemo(
    () => [
      { id: 'finding', label: 'Finding' },
      { id: 'checks', label: 'Checks' },
      ...(hasSeries ? [{ id: 'over-time', label: 'Over time' }] : []),
      ...(hasDrivers ? [{ id: 'where', label: 'Where it came from' }] : []),
      { id: 'receipts', label: 'Receipts' },
    ],
    [hasSeries, hasDrivers],
  )
  const receipt = (id: string) => <Receipt key={id} id={id} behind={behind} onShow={show} />

  return (
    <article ref={article}>
      <FollowBar title={story.headline} verdict={result.verdict} sections={sections} article={article} />
      <header className="border-b border-ink pb-10">
        <div className="flex flex-wrap items-start justify-between gap-x-8 gap-y-3">
          <div className="min-w-0 flex-1 text-sm leading-relaxed text-ink-mute">{byline}</div>
          {actions && <div className="hidden flex-wrap items-center gap-3 sm:flex">{actions}</div>}
        </div>
        <div className="mt-4 grid items-end gap-x-10 gap-y-8 lg:grid-cols-12">
          <div className={hasFigure(recent) ? 'lg:col-span-7' : 'lg:col-span-10'}>
            <h1 className="heading-display break-words text-[2.4rem] sm:text-5xl xl:text-6xl">{story.headline}</h1>
            <div className="mt-8 flex flex-wrap items-center gap-x-8 gap-y-5">
              <div className="animate-in fade-in-0 zoom-in-150 spin-in-6 delay-500 duration-300 fill-mode-backwards motion-reduce:animate-none">
                <VerdictStamp verdict={result.verdict} large />
              </div>
              <p className="max-w-xs text-sm leading-relaxed text-ink-mute">
                {VERDICT[result.verdict].meaning}
                {record && <> {record} <a href="/accuracy" className="underline decoration-ink/40 underline-offset-4 hover:text-ink">See the test</a></>}
              </p>
            </div>
            {checks.length > 0 && (
              <a href="#checks" className={action('quiet', 'mt-5')}>{passed} of {checks.length} checks came back clean</a>
            )}
            {actions && <div className="mt-5 flex flex-wrap items-center gap-3 sm:hidden">{actions}</div>}
          </div>
          <SeriesFigure
            points={recent}
            className="lg:col-span-5"
            caption={`${scope.metric_label}, the last ${Math.min(recent.length, 10)} ${scope.grain}s. Red is the difference from the ${scope.grain} before.`}
          />
        </div>
      </header>

      <div id="finding" className="grid scroll-mt-32 items-start gap-x-14 gap-y-10 pt-12 lg:grid-cols-12">
        <div className={hasNext || ending ? 'lg:col-span-7' : 'lg:col-span-8'}>
          <div className="space-y-6">
            {paragraphs.map((p, i) => (
              <div key={i}>
                <p className="text-xl leading-relaxed">{p.text} {p.evidence.map(receipt)}</p>
                {p.source === 'ai' && <p className="mt-1 text-sm text-ink-mute">Added by AI. Its figures match {p.evidence.join(', ')}.</p>}
              </div>
            ))}
          </div>
          <p className="mt-6 text-sm text-ink-mute">Each number in a box opens the {behind} it came from.</p>
        </div>

        {(hasNext || ending) && (
          <aside className="border border-ink bg-paper-card p-6 lg:col-span-5" aria-label="What to do with it">
            {hasNext && (
              <>
                <h2 className="heading-display text-2xl">What to check next</h2>
                <ol className="mt-4 space-y-3">
                  {story.next_steps.map((s, i) => (
                    <li key={i} className="flex gap-3 leading-relaxed">
                      <span className="tabular text-ink-mute">{i + 1}</span>
                      <span className="min-w-0 break-words">{s}</span>
                    </li>
                  ))}
                </ol>
                <p className="mt-4 text-sm leading-relaxed text-ink-mute">
                  The data shows where a change sits, not what was behind it. These are places to look.
                </p>
              </>
            )}
            {ending && <div className={cn(hasNext && 'mt-6 border-t border-ink/25 pt-6')}>{ending}</div>}
          </aside>
        )}
      </div>

      <div className="space-y-16 pt-16">
        <section id="checks" className="scroll-mt-32">
          <h2 className="heading-display text-4xl">Trying to prove it wrong</h2>
          <p className="mt-3 max-w-2xl leading-relaxed text-ink-mute">
            Most surprising figures have a dull explanation, so these were tested. {canLower(result, checks)}
          </p>
          <ul className="mt-7 grid gap-x-10 md:grid-cols-2">
            {listed.map((c) => (
              <li key={c.id} className="flex gap-4 border-t border-ink/25 py-5">
                <CheckMark mark={markOf(c)} />
                <div className="min-w-0 flex-1">
                  <CheckTitle title={c.title} mark={markOf(c)} />
                  <p className="mt-1 leading-relaxed text-ink-mute">{c.detail} {c.evidence && receipt(c.evidence)}</p>
                </div>
              </li>
            ))}
          </ul>
          {ways && alternatives && (
            <div id="other-ways" className="flex scroll-mt-32 gap-4 border-t border-ink/25 pt-5">
              {choice && <CheckMark mark={markOf(choice)} />}
              <div className="min-w-0 flex-1">
                <CheckTitle title="Would another analyst agree?" mark={choice ? markOf(choice) : undefined} />
                <OtherWays
                  found={ways}
                  choices={alternatives.choices}
                  subject={alternatives.subject}
                  note={choice?.detail.match(/It depends most on .*$/)?.[0]}
                  receipt={receipt}
                />
              </div>
            </div>
          )}
        </section>

        {hasSeries && (
          <section id="over-time" className="scroll-mt-32">
            <h2 className="heading-display text-4xl">Over time</h2>
            {/* The figures being compared, and the key to the two points in the chart. */}
            <dl className="mb-7 mt-5 flex flex-wrap gap-x-12 gap-y-4">
              <Figure label={scope.baseline.label} value={fmt(headline.baseline)} dot="bg-ink" />
              <Figure label={scope.current.label} value={fmt(headline.current)} dot="bg-vermillion" />
              <Figure label="Change" value={fmt(headline.change, true)} />
              {headline.change_pct != null && <Figure label="In percent" value={formatChange(headline.change_pct)} />}
            </dl>
            <SeriesChart result={result} />
          </section>
        )}

        {driver && (
          <section id="where" className="scroll-mt-32">
            <h2 className="heading-display text-4xl">Where it came from</h2>
            <p className="mt-3 max-w-2xl leading-relaxed text-ink-mute">
              The same change, split up. A longer bar carries more of it.
              {followed.size > 0 && ' Red marks the part the finding is about.'}
            </p>
            {result.drivers.length > 1 && (
              <div className="mt-5 flex flex-wrap gap-2" role="group" aria-label="Split the change by">
                {result.drivers.map((d, i) => (
                  <button
                    key={d.dimension}
                    type="button"
                    aria-pressed={i === split}
                    onClick={() => setSplit(i)}
                    className={cn(
                      'min-h-10 border px-3 py-1.5 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink',
                      i === split ? 'border-ink bg-ink text-paper-card' : 'border-ink/30 hover:border-ink',
                    )}
                  >
                    {d.label}
                  </button>
                ))}
              </div>
            )}
            <div className="mt-7">
              <ContributionChart key={driver.dimension} split={driver} scope={scope} focus={followed.get(driver.dimension)} />
              <SourceLink id={driver.evidence} behind={behind} onShow={show} />
            </div>
            {split === 0 && result.drill.map((d) => (
              <div key={d.evidence} className="mt-8 border-l-2 border-ink pl-5 md:ml-10 md:pl-8">
                <ContributionChart split={d} scope={scope} focus={followed.get(d.dimension)} />
                <SourceLink id={d.evidence} behind={behind} onShow={show} />
              </div>
            ))}
          </section>
        )}

        <section id="receipts" className="scroll-mt-32">
          <h2 className="heading-display text-4xl">Receipts</h2>
          <p className="mb-6 mt-3 max-w-2xl leading-relaxed text-ink-mute">{receipts}</p>
          <EvidenceList items={evidence} open={open} onToggle={toggle} datasetId={datasetId} />
        </section>

        {children}
      </div>
    </article>
  )
}

type CheckResult = InvestigationResult['checks'][number]

/** The check that works the change out in other ways. It has its own table under the others. */
const CHOICES = 'choices'
/** Looks at one part on its own. It adds to the finding and cannot count against it. */
const CONTEXT = 'segment'

/** A check that could not be made is marked so, whichever way the server sends it. */
const markOf = (c: CheckResult) =>
  MARK[c.status === 'note' && /^(cannot say|not enough)/i.test(c.detail) ? 'unknown' : c.status] ?? MARK.unknown

/** How many of the checks can lower the grade, and how many came back clean. */
function canLower({ verdict }: InvestigationResult, checks: CheckResult[]): string {
  const passed = checks.filter((c) => c.status === 'pass').length
  const clean = `${passed} of ${checks.length} came back clean.`
  const able = checks.filter((c) => c.can_lower ?? (c.id !== CONTEXT && markOf(c) !== MARK.unknown)).length
  if (verdict === 'flat' || !able) return clean
  return `A doubt in ${able === checks.length ? 'any of them' : `any of ${able} of them`} changes the stamp. ${clean}`
}

/** A query that something on the page points to counts as used, whatever its label says. */
function receiptsOf(result: InvestigationResult, found: Ways | null): EvidenceItem[] {
  const cited = new Set([
    result.headline.evidence,
    ...result.story.paragraphs.flatMap((p) => p.evidence),
    ...[...result.drivers, ...result.drill].map((s) => s.evidence),
    ...result.checks.map((c) => c.evidence),
    ...(found ? [found.main, ...found.others] : []).map((w) => w?.evidence ?? null),
  ])
  return result.evidence.map((e) => (e.used === false && cited.has(e.id) ? { ...e, used: true } : e))
}

/** The figure ends on the period in the story, even if the data goes on after it. */
function upTo(result: InvestigationResult) {
  return result.series.filter((p) => p.period <= result.scope.current.start)
}

function Figure({ label, value, dot }: { label: string; value: string; dot?: string }) {
  return (
    <div>
      <dt className="flex items-center gap-2 text-sm text-ink-mute">
        {dot && <span className={cn('h-2.5 w-2.5 shrink-0 rounded-full', dot)} aria-hidden />}
        <span className="first-letter:uppercase">{label}</span>
      </dt>
      <dd className="tabular mt-1 text-2xl font-semibold">{value}</dd>
    </div>
  )
}

/** The number of a query, right after what it supports. Opens it in the receipts. */
function Receipt({ id, behind, onShow }: { id: string; behind: string; onShow: (id: string) => void }) {
  return (
    <button
      type="button"
      onClick={() => onShow(id)}
      aria-label={`Show the ${behind} behind this, ${id}`}
      className="tabular relative ml-1 inline-block border border-ink/40 bg-paper-card px-1.5 py-1 align-[0.15em] text-xs font-medium leading-none text-ink before:absolute before:-inset-x-0.5 before:-inset-y-2.5 hover:border-ink hover:bg-ink hover:text-paper-card focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ink"
    >
      {id}
    </button>
  )
}

function SourceLink({ id, behind, onShow }: { id: string; behind: string; onShow: (id: string) => void }) {
  return (
    <button type="button" onClick={() => onShow(id)} className={action('quiet', 'mt-1 text-sm font-normal')}>
      See the {behind}, {id}
    </button>
  )
}

const MARK: Record<CheckStatus, { Icon: typeof Check; label: string; className: string }> = {
  pass: { Icon: Check, label: 'Clean', className: 'border-ink text-ink' },
  warn: { Icon: TriangleAlert, label: 'Raises a doubt', className: 'border-vermillion bg-vermillion text-paper-card' },
  note: { Icon: Info, label: 'Worth knowing', className: 'border-ink/40 text-ink-mute' },
  unknown: { Icon: CircleHelp, label: 'Could not tell', className: 'border-ink/40 text-ink-mute' },
}

type Mark = (typeof MARK)[CheckStatus]

/** The word for it is written beside the title. */
function CheckMark({ mark: { Icon, className } }: { mark: Mark }) {
  return (
    <span className={cn('grid h-8 w-8 shrink-0 place-items-center border', className)} aria-hidden>
      <Icon className="h-4 w-4" />
    </span>
  )
}

function CheckTitle({ title, mark }: { title: string; mark?: Mark }) {
  return (
    <div className="flex flex-wrap items-baseline justify-between gap-x-4">
      <h3 className="font-semibold">{title}</h3>
      {mark && <p className="text-sm text-ink-mute">{mark.label}</p>}
    </div>
  )
}
